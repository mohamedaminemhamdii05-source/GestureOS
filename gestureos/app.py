"""Application state machine: setup -> locked -> login -> active -> locked."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from enum import Enum, auto

import cv2
import numpy as np

from .actions.dispatcher import ActionDispatcher, Feedback
from .auth.enrollment import SAMPLES, Enrollment
from .auth.face_recognizer import Face, FaceRecognizer, TemplateMatcher
from .auth.liveness import FaceMeter, FaceMetrics
from .auth.session import FaceInput, Lockout, LoginAttempt, Session
from .camera import FINISHED, LOST, OPENING, Frame, FrameSource
from .config import Config
from .gestures.classifier import INDEX_MCP, MIDDLE_MCP, PINKY_MCP, WRIST, PoseClassifier
from .gestures.hand_tracker import HandObservation, HandTracker
from .gestures.state_machine import Command, GestureController, HandInput
from .i18n import Translator
from .storage.db import DuplicateUserError, Storage, wipe
from .ui import screens
from .ui.canvas import GOLD, GREEN, RED, Color
from .ui.window import BACKSPACE, ENTER, ESC, SPACE, Window

log = logging.getLogger(__name__)

_PIN_MIN, _TEXT_MAX = 6, 32
_PRESENCE_PERIOD = 2.0  # seconds between two checks that the user is still there
_PRESENCE_MARGIN = 0.08  # the session check is slightly more tolerant than the login
_EMBED_PERIOD = 0.12  # seconds between two embeddings during a login
_TOAST_SECONDS = 2.5


class State(Enum):
    SETUP_PIN = auto()
    SETUP_PIN2 = auto()
    ASK_PIN = auto()
    ASK_NAME = auto()
    ENROLL = auto()
    LOCKED = auto()
    LOGIN = auto()
    ACTIVE = auto()
    MENU = auto()
    DELETE_USER = auto()
    WIPE = auto()


_TEXT_STATES = {State.SETUP_PIN, State.SETUP_PIN2, State.ASK_PIN, State.ASK_NAME,
                State.DELETE_USER}


class App:
    """Owns the main loop. Everything that touches the outside world is injected.

    ``storage=None`` selects the demo mode: no login and no stored data. It refuses real
    backends, so that a video file can never control the PC.
    """

    def __init__(self, config: Config, source: FrameSource, dispatcher: ActionDispatcher,
                 window: Window, storage: Storage | None,
                 wall_clock: Callable[[], float] = time.time) -> None:
        if storage is None and not dispatcher.simulated:
            raise ValueError("the demo mode requires simulated backends")
        self.cfg = config
        self.source = source
        self.dispatcher = dispatcher
        self.window = window
        self.storage = storage
        self.demo = storage is None
        self.tr = Translator((storage.language if storage else None) or config.language)
        self.state = State.ACTIVE
        self.frames = 0
        self.commands: list[Command] = []  # what was recognised, for the demo summary

        self._recognizer: FaceRecognizer | None = None
        self._meter: FaceMeter | None = None
        self._tracker: HandTracker | None = None
        self._classifier = PoseClassifier()
        self._gestures = GestureController(config)
        self._matcher = TemplateMatcher({})
        self._attempt: LoginAttempt | None = None
        self._enrollment: Enrollment | None = None
        self._session: Session | None = None

        self._text = ""
        self._error = ""
        self._first_pin = ""
        self._new_name = ""
        self._after_pin = State.MENU
        self._admin = False  # True only between a correct PIN and leaving the menus
        self._toast: tuple[str, Color, float] = ("", GOLD, 0.0)
        self._show_help = True
        self._image: np.ndarray | None = None  # last mirrored picture
        self._faces: list[Face] = []
        self._hand: HandObservation | None = None
        self._next_embed = 0.0
        self._next_presence = 0.0
        self._fps = 0.0
        self._last_frame_at = 0.0
        self._quit = False

        if storage is not None:
            self._face_lockout = Lockout(storage, "face", config.auth, wall_clock)
            self._pin_lockout = Lockout(storage, "pin", config.auth, wall_clock)
            self._reload_templates()
            self._enter_start()

    # -- main loop ---------------------------------------------------------------
    def run(self, max_seconds: float | None = None) -> None:
        """Run until the user quits, the video ends or ``max_seconds`` of source time pass."""
        period = 1 / self.cfg.camera.max_fps
        started = self.source.now()
        try:
            while not self._quit and not self.window.closed:
                loop_start = time.monotonic()
                frame = self.source.read(0.1)
                if self.source.status == FINISHED:
                    break
                if max_seconds is not None and self.source.now() - started >= max_seconds:
                    break
                self.step(frame)
                if not self.demo:
                    time.sleep(max(0.0, period - (time.monotonic() - loop_start)))
        finally:
            self.close()

    def step(self, frame: Frame | None) -> None:
        """Process one frame (None when the camera has nothing new) and redraw."""
        t = frame.t if frame else self.source.now()
        for item in self.dispatcher.feedback():
            self._on_feedback(item, t)
        if frame:
            self._count_fps()
            self._image = cv2.flip(frame.image, 1)
            self._process(self._image, t)
        elif self.source.status in (OPENING, LOST):
            self._image = None
            self._hand = None
        self._check_session(t)
        key = self.window.show(self._draw(t))
        if key is not None:
            self._on_key(key, t)

    def close(self) -> None:
        """Release the models. The caller owns the source, dispatcher, storage and window."""
        for model in (self._tracker, self._meter):
            if model:
                model.close()
        self._tracker = self._meter = None

    def _count_fps(self) -> None:
        self.frames += 1
        now = time.perf_counter()
        if self._last_frame_at:
            rate = 1 / max(now - self._last_frame_at, 1e-6)
            self._fps = 0.9 * self._fps + 0.1 * rate if self._fps else rate
        self._last_frame_at = now

    # -- vision --------------------------------------------------------------------
    @property
    def recognizer(self) -> FaceRecognizer:
        if self._recognizer is None:
            self._recognizer = FaceRecognizer()
        return self._recognizer

    def _measure(self, image: np.ndarray, t: float) -> FaceMetrics | None:
        if self._meter is None:
            self._meter = FaceMeter()
        return self._meter.measure(image, t)

    def _process(self, image: np.ndarray, t: float) -> None:
        if self.state is State.LOGIN:
            self._process_login(image, t)
        elif self.state is State.ENROLL:
            self._process_enrollment(image, t)
        elif self.state is State.ACTIVE:
            self._process_gestures(image, t)
            if not self.demo and t >= self._next_presence:
                self._next_presence = t + _PRESENCE_PERIOD
                self._check_presence(image, t)

    def _process_login(self, image: np.ndarray, t: float) -> None:
        assert self._attempt is not None and self.storage is not None
        attempt = self._attempt
        self._faces = self.recognizer.detect(image)
        face_input = None
        if len(self._faces) == 1:
            face = self._faces[0]
            metrics = self._measure(image, t)
            if metrics:
                embedding = None
                if t >= self._next_embed:
                    self._next_embed = t + _EMBED_PERIOD
                    embedding = self.recognizer.embed(self.recognizer.align(image, face))
                face_input = FaceInput(face.center, face.width, metrics, embedding)
        attempt.update(t, len(self._faces), face_input)
        if attempt.status == "accepted" and attempt.user:
            self._face_lockout.success()
            self.storage.log_event("login_ok", attempt.user)
            self._go(State.ACTIVE)
            self._session = Session(attempt.user, t, self.cfg.auth)
            self._next_presence = t + _PRESENCE_PERIOD
            self._say(self.tr("welcome_user", name=attempt.user), GREEN, t)
        elif attempt.status == "rejected":
            delay = self._face_lockout.failure()
            self.storage.log_event("login_failed", attempt.user, attempt.reason)
            log.warning("login failed: %s (lockout %.0f s)", attempt.reason, delay)
            self._go(State.LOCKED)
            self._say(self.tr(attempt.reason), RED, t)

    def _process_enrollment(self, image: np.ndarray, t: float) -> None:
        assert self._enrollment is not None and self.storage is not None
        self._faces = self.recognizer.detect(image)
        metrics = self._measure(image, t) if len(self._faces) == 1 else None
        self._enrollment.update(t, image, self._faces, metrics)
        if not self._enrollment.done:
            return
        samples = self._enrollment.embeddings
        mean = samples.mean(axis=0)
        known, score = self._matcher.best(mean / np.linalg.norm(mean))
        if known and score >= self.cfg.auth.similarity_threshold:
            self._say(self.tr("face_taken", name=known), RED, t)
            self._go(State.MENU)
            return
        try:
            self.storage.add_user(self._new_name, samples)
        except DuplicateUserError:
            self._error = self.tr("name_taken")
            self._go(State.ASK_NAME, keep_error=True)
            return
        self.storage.log_event("user_added", self._new_name)
        self._reload_templates()
        self._say(self.tr("enrolled", name=self._new_name), GREEN, t)
        self._start_login()

    def _process_gestures(self, image: np.ndarray, t: float) -> None:
        if self._tracker is None:
            self._tracker = HandTracker(self.cfg.gestures.hand)
        self._hand = self._tracker.detect(image, t)
        hand_input = None
        if self._hand:
            points = self._hand.pixels / self._hand.image_size[1]
            # Knuckles and wrist stay put when fingers fold, unlike the fingertips.
            center = points[[WRIST, INDEX_MCP, MIDDLE_MCP, PINKY_MCP]].mean(axis=0)
            palm = max(float(np.linalg.norm(points[WRIST] - points[MIDDLE_MCP])),
                       float(np.linalg.norm(points[INDEX_MCP] - points[PINKY_MCP])))
            hand_input = HandInput(self._classifier.classify(self._hand.shape),
                                   float(center[0]), float(center[1]), palm)
        else:
            self._classifier.reset()
        for command in self._gestures.update(t, hand_input, self.dispatcher.volume):
            self._on_command(command, t)

    def _check_presence(self, image: np.ndarray, t: float) -> None:
        assert self._session is not None
        seen = "nobody"
        for face in self.recognizer.detect(image):
            if not face.frontal:
                seen = "unclear" if seen == "nobody" else seen
                continue
            score = self._matcher.score(
                self._session.user, self.recognizer.embed(self.recognizer.align(image, face)))
            if score >= self.cfg.auth.similarity_threshold - _PRESENCE_MARGIN:
                seen = "user"
                break
            seen = "stranger"
        self._session.presence(t, seen)

    # -- events ----------------------------------------------------------------------
    def _on_command(self, command: Command, t: float) -> None:
        log.debug("command %s", command)
        self.commands.append(command)
        if self._session:
            self._session.activity(t)
        if command.kind == "volume":
            self.dispatcher.set_volume(command.value)
        elif command.kind == "action":
            self.dispatcher.execute(command.action, self.cfg.brightness.step)
        else:
            enabled = command.kind == "enabled"
            self._say(self.tr("gestures_on" if enabled else "gestures_off"),
                      GREEN if enabled else GOLD, t)

    def _on_feedback(self, item: Feedback, t: float) -> None:
        """Announce a result only once the operating system has confirmed it."""
        if not item.ok:
            self._say(self.tr("failed", what=f"{self.tr('act_' + item.action)} ({item.detail})"),
                      RED, t)
        elif item.action == "mute":
            self._say(self.tr("sound_off" if item.value else "sound_on"), GOLD, t)
        elif item.action == "lock_screen":
            self._gestures.pause()
            self._lock("screen_locked", t)
        elif item.action != "volume":
            value = f" {item.value} %" if item.action.startswith("brightness") else ""
            self._say(self.tr("act_" + item.action) + value, GREEN, t)

    def _check_session(self, t: float) -> None:
        if self.demo or self.state is State.LOCKED:
            return
        if self.dispatcher.screen_locked and self.storage and self.storage.users():
            self._lock("screen_locked", t)
        elif self._session:
            reason = self._session.expired(t)
            if reason:
                self._lock(reason, t)

    def _lock(self, reason: str, t: float) -> None:
        if self.storage is None:
            return
        self.storage.log_event("locked", self._session.user if self._session else None, reason)
        self._go(State.LOCKED)
        self._say(self.tr("lock_" + reason), GOLD, t)

    # -- navigation --------------------------------------------------------------------
    def _enter_start(self) -> None:
        assert self.storage is not None
        if not self.storage.has_pin():
            self._go(State.SETUP_PIN)
        elif not self.storage.users():
            self._ask_pin(State.ASK_NAME)
        else:
            self._start_login()

    def _go(self, state: State, keep_error: bool = False) -> None:
        self.state = state
        self._text = ""
        self._faces = []
        self._hand = None
        self._session = None
        self._gestures.pause()
        if not keep_error:
            self._error = ""
        if state in (State.LOCKED, State.LOGIN, State.ACTIVE):
            self._admin = False

    def _ask_pin(self, then: State) -> None:
        self._after_pin = then
        self._go(State.ASK_PIN)

    def _start_login(self) -> None:
        if self._face_lockout.remaining() > 0:
            self._go(State.LOCKED)
            return
        self._attempt = LoginAttempt(self._matcher, self.cfg.auth)
        self._go(State.LOGIN)

    def _reload_templates(self) -> None:
        assert self.storage is not None
        self._matcher = TemplateMatcher(self.storage.load_templates())

    def _leave_menu(self) -> None:
        assert self.storage is not None
        if self.storage.users():
            self._go(State.LOCKED)
        else:
            self._enter_start()

    # -- keyboard ----------------------------------------------------------------------
    def _on_key(self, key: int, t: float) -> None:
        if self.state in _TEXT_STATES:
            self._on_text_key(key, t)
            return
        char = chr(key).lower()
        if self.state is State.ENROLL:
            if key == ESC:
                self._leave_menu()
        elif self.state is State.MENU:
            self._on_menu_key(key, char)
        elif self.state is State.WIPE:
            if char in ("y", "o"):  # yes / oui
                self._wipe()
            elif key == ESC:
                self._go(State.MENU)
        elif char == "q" or key == ESC:
            self._quit = True
        elif char == "h":
            self._show_help = not self._show_help
        elif self.demo:
            return
        elif char == "m":
            self._ask_pin(State.MENU)
        elif char == "l":
            self._go(State.LOCKED)
        elif key == SPACE and self.state is State.LOCKED:
            self._start_login()

    def _on_menu_key(self, key: int, char: str) -> None:
        assert self.storage is not None
        if not self._admin:  # defence in depth: the menu is only reachable through the PIN
            self._go(State.LOCKED)
        elif key == ESC:
            self._leave_menu()
        elif char == "1":
            self._go(State.ASK_NAME)
        elif char == "2" and self.storage.users():
            self._go(State.DELETE_USER)
        elif char == "3":
            self._go(State.SETUP_PIN)
        elif char == "4":
            self.tr.toggle()
            self.storage.language = self.tr.language
        elif char == "5":
            self._go(State.WIPE)

    def _on_text_key(self, key: int, t: float) -> None:
        if key == ESC:
            self._cancel_text()
        elif key == BACKSPACE:
            self._text = self._text[:-1]
        elif key == ENTER:
            self._submit_text(t)
        elif len(self._text) < _TEXT_MAX:
            char = bytes([key]).decode("cp1252", errors="ignore")
            if char.isprintable():
                self._text += char

    def _cancel_text(self) -> None:
        assert self.storage is not None
        if not self.storage.users():  # first run: there is nothing to go back to
            self._quit = True
        elif self.state is State.ASK_PIN:
            self._go(State.LOCKED)
        else:
            self._go(State.MENU)

    def _submit_text(self, t: float) -> None:
        assert self.storage is not None
        text, self._text, self._error = self._text, "", ""
        if self.state is State.SETUP_PIN:
            if len(text) < _PIN_MIN:
                self._error = self.tr("pin_short")
            else:
                self._first_pin = text
                self._go(State.SETUP_PIN2)
        elif self.state is State.SETUP_PIN2:
            self._confirm_new_pin(text, t)
        elif self.state is State.ASK_PIN:
            self._verify_pin(text)
        elif self.state is State.ASK_NAME:
            name = " ".join(text.split())
            if name.lower() in (user.name.lower() for user in self.storage.users()):
                self._error = self.tr("name_taken")
            elif name:
                self._begin_enrollment(name)
        elif self.state is State.DELETE_USER:
            self._delete_user(text, t)

    def _confirm_new_pin(self, text: str, t: float) -> None:
        assert self.storage is not None
        first, self._first_pin = self._first_pin, ""
        # Either the very first run, or an administrator changing the PIN from the menu.
        if self.storage.has_pin() and not self._admin:
            self._go(State.LOCKED)
            return
        if text != first:
            self._error = self.tr("pin_differs")
            self._go(State.SETUP_PIN, keep_error=True)
            return
        self.storage.set_pin(text)
        self.storage.log_event("pin_set")
        self._admin = True
        if self.storage.users():
            self._say(self.tr("pin_changed"), GREEN, t)
            self._go(State.MENU)
        else:
            self._go(State.ASK_NAME)

    def _verify_pin(self, text: str) -> None:
        assert self.storage is not None
        if self._pin_lockout.remaining() > 0:
            return
        if self.storage.check_pin(text):
            self._pin_lockout.success()
            self.storage.log_event("admin_ok")
            self._admin = True
            self._go(self._after_pin)
        else:
            self._pin_lockout.failure()
            self.storage.log_event("admin_failed")
            self._error = self.tr("pin_wrong")

    def _begin_enrollment(self, name: str) -> None:
        if not self._admin:
            self._go(State.LOCKED)
            return
        self._new_name = name
        self._enrollment = Enrollment(self.recognizer)
        self._go(State.ENROLL)

    def _delete_user(self, text: str, t: float) -> None:
        assert self.storage is not None
        users = self.storage.users()
        if not self._admin or not text.isdecimal() or not 1 <= int(text) <= len(users):
            return
        user = users[int(text) - 1]
        self.storage.delete_user(user.id)
        self.storage.log_event("user_deleted", user.name)
        self._reload_templates()
        self._say(self.tr("deleted", name=user.name), GREEN, t)
        self._go(State.MENU)

    def _wipe(self) -> None:
        assert self.storage is not None
        if not self._admin:
            self._go(State.LOCKED)
            return
        self.storage.close()
        wipe(self.storage.data_dir)
        log.info("all stored data deleted on request")
        self._quit = True

    # -- drawing -------------------------------------------------------------------------
    def _say(self, text: str, color: Color, t: float) -> None:
        self._toast = (text, color, t + _TOAST_SECONDS)

    def _draw(self, t: float) -> np.ndarray:
        image = screens.background(self._image)
        scale = image.shape[1] / self._image.shape[1] if self._image is not None else 1.0
        live = self.state in (State.ACTIVE, State.LOGIN, State.ENROLL)
        if self._image is None and live:
            lost = self.source.status == LOST
            screens.draw_message(image, self.tr("camera_lost" if lost else "camera_opening"),
                                 RED if lost else GOLD)
            return image
        if self.state is State.ACTIVE:
            self._draw_active(image, scale)
        elif self.state is State.LOGIN:
            self._draw_login(image, scale, t)
        elif self.state is State.ENROLL:
            self._draw_enrollment(image, scale)
        elif self.state is State.LOCKED:
            wait = self._face_lockout.remaining()
            lines = [self.tr("locked_out", s=int(wait) + 1)] if wait > 0 else []
            lines += [self.tr(key) for key in ("key_login", "key_admin", "key_quit")]
            screens.draw_dialog(image, self.tr("locked"), lines)
        else:
            self._draw_dialogs(image)
        text, color, until = self._toast
        if text and t < until:
            screens.draw_message(image, text, color)
        return image

    def _draw_active(self, image: np.ndarray, scale: float) -> None:
        gestures, system = self._gestures, self.dispatcher
        if self._hand:
            screens.draw_hand(image, self._hand.pixels, scale, gestures.enabled)
        rows = [(self.tr("pose_ok_sign"), self.tr("act_toggle"))]
        rows += [(self.tr("pose_" + gesture), self.tr("act_" + action))
                 for gesture, action in self.cfg.mapping.items() if action != "none"]
        screens.draw_hud(image, screens.HudState(
            user=self._session.user if self._session else "", pose=gestures.pose,
            enabled=gestures.enabled, pending=gestures.pending_action,
            progress=gestures.progress,
            lock_seconds=(1 - gestures.progress) * self.cfg.gestures.lock_hold,
            volume=system.volume, muted=system.muted, brightness=system.brightness,
            fps=self._fps, demo=self.demo, help_rows=rows if self._show_help else ()), self.tr)

    def _draw_login(self, image: np.ndarray, scale: float, t: float) -> None:
        assert self._attempt is not None
        attempt = self._attempt
        if attempt.hint:
            hint = attempt.hint
        elif attempt.status == "challenge":
            hint = attempt.liveness.prompt
        else:
            hint = {"searching": "look_camera", "confirming": "confirming"}.get(
                attempt.status, "identifying")
        box = self._faces[0].box if len(self._faces) == 1 else None
        left = attempt.remaining(t)
        screens.draw_face_prompt(image, box, scale, f"{left:.0f} s", self.tr(hint),
                                 left / self.cfg.auth.attempt_timeout)

    def _draw_enrollment(self, image: np.ndarray, scale: float) -> None:
        assert self._enrollment is not None
        box = self._faces[0].box if len(self._faces) == 1 else None
        good = self._enrollment.hint == "hold_still"
        screens.draw_face_prompt(image, box, scale, self.tr("enrolling", name=self._new_name),
                                 self.tr(self._enrollment.hint), self._enrollment.count / SAMPLES,
                                 GREEN if good else GOLD)

    def _draw_dialogs(self, image: np.ndarray) -> None:
        assert self.storage is not None
        tr, masked, keys = self.tr, "*" * len(self._text), self.tr("input_keys")
        if self.state is State.SETUP_PIN:
            title = tr("menu_pin")[3:] if self.storage.has_pin() else tr("welcome")
            screens.draw_dialog(image, title, [tr("setup_pin")], masked, keys, self._error)
        elif self.state is State.SETUP_PIN2:
            screens.draw_dialog(image, tr("enter_pin"), [tr("setup_pin2")], masked, keys)
        elif self.state is State.ASK_PIN:
            wait = self._pin_lockout.remaining()
            error = tr("locked_out", s=int(wait) + 1) if wait > 0 else self._error
            screens.draw_dialog(image, tr("enter_pin"), [], masked, keys, error)
        elif self.state is State.ASK_NAME:
            screens.draw_dialog(image, tr("enter_name"), [tr("privacy")], self._text, keys,
                                self._error)
        elif self.state is State.MENU:
            items = ("menu_add", "menu_delete", "menu_pin", "menu_language", "menu_wipe")
            screens.draw_dialog(image, tr("menu"), [tr(k) for k in items], footer=tr("menu_back"))
        elif self.state is State.DELETE_USER:
            names = [f"{i}  {u.name}" for i, u in enumerate(self.storage.users(), 1)]
            screens.draw_dialog(image, tr("menu_delete")[3:], [tr("delete_title"), *names],
                                self._text, keys)
        elif self.state is State.WIPE:
            screens.draw_dialog(image, tr("menu_wipe")[3:], [tr("wipe_title")],
                                footer=tr("wipe_confirm"))
