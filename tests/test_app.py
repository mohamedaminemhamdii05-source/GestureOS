"""The whole application, headless, on real footage and with scripted keys."""

from __future__ import annotations

import functools

import cv2
import numpy as np
import pytest
from conftest import ListSource, image, video_frames

from gestureos import app as app_module
from gestureos.actions.base import Backends
from gestureos.actions.dispatcher import ActionDispatcher
from gestureos.actions.fallback import SimulatedAudio, SimulatedBrightness, SimulatedSystem
from gestureos.app import App, State
from gestureos.auth.liveness import BLINK, TURN_RIGHT
from gestureos.auth.session import LoginAttempt, Session
from gestureos.camera import LOST
from gestureos.config import Config
from gestureos.ui.window import ESC, HeadlessWindow

PIN = "246810"
BLANK = np.full((360, 640, 3), 120, np.uint8)


@pytest.fixture(autouse=True)
def fixed_challenges(monkeypatch):
    """The order in which person A happens to blink and turn in the footage."""
    monkeypatch.setattr(app_module, "LoginAttempt", functools.partial(
        LoginAttempt, challenges=lambda _: [BLINK, TURN_RIGHT]))


@pytest.fixture(scope="module")
def person_a():
    return video_frames("person_a.mp4")


@pytest.fixture(scope="module")
def person_b():
    return video_frames("person_b.mp4")


class Bench:
    """An App plus helpers to type keys and feed pictures."""

    def __init__(self, storage, dispatcher, config=None):
        self.source = ListSource([])
        self.window = HeadlessWindow()
        self.clock = [1000.0]
        self.app = App(config or Config(), self.source, dispatcher, self.window, storage,
                       lambda: self.clock[0])
        self.storage = storage

    def feed(self, frames):
        self.source.images += list(frames)
        for _ in range(len(frames)):
            self.app.step(self.source.read(0))
        return self.app.state

    def type(self, text):
        for char in text:
            self.app._on_key(ord(char), self.source.now())
        return self.app.state

    def setup(self, frames, name="Alice"):
        assert self.app.state is State.SETUP_PIN
        self.type(PIN + "\r")
        assert self.type(PIN + "\r") is State.ASK_NAME
        assert self.type(name + "\r") is State.ENROLL
        assert self.feed(frames[:36]) is State.LOGIN
        return self


@pytest.fixture
def bench(storage, dispatcher, person_a):
    b = Bench(storage, dispatcher)
    yield b.setup(person_a)
    b.app.close()


def events(storage):
    return [e[1] for e in storage.events()]


def test_first_run_then_login_with_the_real_face(bench, person_a, storage):
    used = next((i for i, frame in enumerate(person_a)
                 if bench.feed([frame]) is State.ACTIVE), None)
    assert bench.app.state is State.ACTIVE, bench.app._attempt.status
    assert used > 72  # not before the head turn (about 6 s into the footage)
    assert bench.app._session.user == "Alice"
    assert events(storage)[:2] == ["login_ok", "user_added"]


def test_c6_still_picture_of_the_user_is_refused(bench, person_a, storage):
    still = person_a[2]
    moving = [np.roll(still, int(6 * np.sin(i / 5)), axis=1) for i in range(250)]
    assert bench.feed(moving) is State.LOCKED
    assert storage.events()[0][1:] == ("login_failed", "Alice", "timeout")


def test_c1_c2_h9_stranger_is_refused_locked_out_and_cannot_register(
        bench, person_b, storage):
    for _ in range(3):
        assert bench.feed(person_b[:40]) is State.LOCKED
        bench.type(" ")
    assert bench.app.state is State.LOCKED  # SPACE is ignored during the lockout
    assert events(storage)[:3] == ["login_failed"] * 3
    assert bench.app._face_lockout.remaining() == 30
    for keys in ("r", "y", "1", "R", "intruder\r"):
        bench.type(keys)
        assert bench.app.state is State.LOCKED
    assert bench.type("m") is State.ASK_PIN
    for guess in ("000000", "111111", "222222"):
        assert bench.type(guess + "\r") is State.ASK_PIN
    bench.type(PIN + "\r")  # even the right PIN must now wait
    assert bench.app.state is State.ASK_PIN
    assert [u.name for u in storage.users()] == ["Alice"]
    bench.clock[0] += 31
    assert bench.type(PIN + "\r") is State.MENU


def test_c3_admin_screens_refuse_without_pin(bench):
    for state, keys in ((State.MENU, "1"), (State.ASK_NAME, "Eve\r"), (State.WIPE, "y"),
                        (State.SETUP_PIN2, "x\r")):
        bench.app.state = state
        bench.type(keys)
        assert bench.app.state is State.LOCKED
    assert bench.storage.check_pin(PIN)


def test_cancelled_registration_gives_no_access(bench, storage):
    bench.type("m" + PIN + "\r" + "1" + "Eve\r")
    assert bench.app.state is State.ENROLL
    assert bench.type(chr(ESC)) is State.LOCKED
    assert len(storage.users()) == 1


def test_admin_menu(bench, person_a, person_b, storage):
    bench.type("m" + PIN + "\r")
    language = bench.app.tr.language
    bench.type("4")
    assert bench.app.tr.language != language and storage.language == bench.app.tr.language
    bench.type("1" + "alice\r")
    assert bench.app.state is State.ASK_NAME and bench.app._error  # duplicate name
    bench.type("Alice 2\r")
    assert bench.feed(person_a[:40]) is State.MENU  # duplicate face
    bench.type("1" + "Bob\r")
    assert bench.feed(person_b[:40]) is State.LOGIN
    assert [u.name for u in storage.users()] == ["Alice", "Bob"]
    bench.type("m" + PIN + "\r" + "2" + "9\r")
    assert bench.app.state is State.DELETE_USER
    bench.type("1\r")
    assert [u.name for u in storage.users()] == ["Bob"]
    bench.type("3" + "abcdefg\r" + "abcdefX\r")
    assert bench.app.state is State.SETUP_PIN
    bench.type("abcdefg\r" + "abcdefg\r")
    assert bench.app.state is State.MENU and storage.check_pin("abcdefg")


def test_delete_all_data_from_the_menu(bench, storage):
    bench.type("m" + PIN + "\r" + "5")
    assert bench.type(chr(ESC)) is State.MENU
    bench.type("5y")
    assert not (storage.data_dir / "gestureos.db").exists()
    assert bench.app._quit


def test_setup_validation(storage, dispatcher):
    bench = Bench(storage, dispatcher)
    bench.type("123\r")
    assert bench.app._error and bench.app.state is State.SETUP_PIN
    bench.type("12345\x086789\r")  # with a backspace
    assert bench.type("12346789\r") is State.ASK_NAME
    bench.type("  \r")
    assert bench.app.state is State.ASK_NAME
    bench.type(chr(ESC))
    assert bench.app._quit


def test_setup_interrupted_before_first_face_still_needs_the_pin(storage, dispatcher):
    storage.set_pin(PIN)
    bench = Bench(storage, dispatcher)
    assert bench.app.state is State.ASK_PIN
    assert bench.type("wrong-pin\r") is State.ASK_PIN
    assert bench.type(PIN + "\r") is State.ASK_NAME


def activate(bench):
    bench.app._go(State.ACTIVE)
    bench.app._session = Session("Alice", bench.source.now(), bench.app.cfg.auth)
    bench.app._next_presence = 0


@pytest.mark.parametrize(("who", "seconds", "state"), [
    ("a", 3, State.ACTIVE), ("b", 7, State.LOCKED), ("nobody", 12, State.LOCKED)])
def test_h8_session_follows_the_user(bench, person_a, person_b, who, seconds, state):
    activate(bench)
    frames = {"a": person_a[:36], "b": person_b[:90], "nobody": [BLANK] * 150}[who]
    assert bench.feed(frames[:seconds * 12]) is state


def test_relock_with_windows_and_with_the_key(bench, dispatcher):
    activate(bench)
    assert bench.type("l") is State.LOCKED
    activate(bench)
    dispatcher.screen_locked = True
    assert bench.feed([BLANK]) is State.LOCKED
    assert bench.storage.events()[0][3] == "screen_locked"


def test_camera_loss_is_explained_and_recovers(bench, person_a):
    bench.source.status = LOST
    bench.app.step(None)
    assert bench.app._image is None and bench.app.state is State.LOGIN
    bench.source.status = "running"
    bench.feed(person_a[:3])
    assert bench.app._faces


# -- gestures through the real hand model ----------------------------------------------------

def clip(name, seconds, dy=(0, 0), fps=12):
    picture = cv2.resize(image(name), (480, 360) if name != "call_me.jpg" else (540, 360))
    frames = []
    count = round(seconds * fps)
    for i in range(count):
        shift = dy[0] + (dy[1] - dy[0]) * i / max(count - 1, 1)
        frames.append(cv2.warpAffine(picture, np.float32([[1, 0, 50], [0, 1, shift]]), (640, 360),
                                     borderMode=cv2.BORDER_REPLICATE))
    return frames


@pytest.fixture(scope="module")
def gesture_show():
    gap = [BLANK] * 6
    return (clip("fist.jpg", 2) + gap  # before activation: must be ignored
            + clip("ok_sign.jpg", 1.5) + gap + clip("fist.jpg", 1.2) + gap
            + clip("pointing_up.jpg", 1, (40, 40)) + clip("pointing_up.jpg", 1.5, (40, -60))
            + clip("pointing_up.jpg", 0.7, (-60, -60)) + gap
            + clip("victory.jpg", 1.5) + gap + clip("call_me.jpg", 3.8) + gap)


def demo(frames):
    backends = Backends(SimulatedAudio(40), SimulatedBrightness(50), SimulatedSystem(), True)
    worker = ActionDispatcher(backends)
    worker.start()
    worker.flush()
    app = App(Config(), ListSource(frames), worker, HeadlessWindow(), None)
    app.run()
    worker.flush()
    worker.stop()
    return app, backends


def test_gesture_show_end_to_end(gesture_show):
    app, backends = demo(gesture_show)
    names = [c.action or c.kind for c in app.commands]
    assert names[:2] == ["enabled", "mute"]
    assert names[-1] == "lock_screen"
    assert {"volume", "brightness_up"} < set(names)
    assert backends.audio.muted and backends.audio.volume > 60
    assert backends.brightness.level > 50
    assert backends.system.locks == 1
    assert app.window.last.shape[1] == 960


def test_video_can_never_drive_the_real_pc():
    worker = ActionDispatcher(Backends(SimulatedAudio(), SimulatedBrightness(), SimulatedSystem()))
    with pytest.raises(ValueError, match="simulated"):
        App(Config(), ListSource([]), worker, HeadlessWindow(), None)


def test_lock_gesture_locks_the_session_too(bench, dispatcher):
    activate(bench)
    dispatcher.execute("lock_screen")
    dispatcher.flush()
    bench.app.step(None)
    assert bench.app.state is State.LOCKED


def test_failures_are_shown_not_hidden(bench, dispatcher, monkeypatch):
    from gestureos.actions.base import BackendError

    def fail(level):
        raise BackendError("no such monitor")
    activate(bench)
    monkeypatch.setattr(dispatcher._backends.brightness, "set", fail)
    dispatcher.execute("brightness_up")
    dispatcher.flush()
    bench.app.step(None)
    assert "no such monitor" in bench.app._toast[0]
