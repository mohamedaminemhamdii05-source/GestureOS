"""Runs OS calls in worker threads so that a slow driver never freezes the video.

On real hardware the first WMI brightness query can take more than 10 seconds.
"""

from __future__ import annotations

import logging
import queue
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from .base import BackendError, Backends

log = logging.getLogger(__name__)

# action -> key passed to SystemBackend.press
KEYS = {
    "play_pause": "play_pause", "next_track": "next_track", "previous_track": "previous_track",
    "next_slide": "right", "previous_slide": "left",
}
_POLL_SECONDS = 2.0


@dataclass(frozen=True)
class Feedback:
    """Result of an action, shown in the HUD only after the OS confirmed it."""

    action: str
    ok: bool
    value: int | bool | None = None
    detail: str = ""


class _Worker(threading.Thread):
    """Executes jobs in order; a pending job with the same key is replaced by the new one."""

    def __init__(self, name: str, poll: Callable[[], None]) -> None:
        super().__init__(name=name, daemon=True)
        self._poll = poll
        self._jobs: dict[object, Callable[[], None]] = {}
        self._cond = threading.Condition()
        self._stopping = False
        self._busy = False
        self._ready = False  # becomes True after the first poll

    def submit(self, job: Callable[[], None], key: object | None = None) -> None:
        with self._cond:
            self._jobs[key if key is not None else object()] = job
            self._cond.notify_all()

    def run(self) -> None:
        com = _com_initialize()
        next_poll = 0.0
        while True:
            with self._cond:
                if not self._jobs and not self._stopping:
                    self._cond.wait(max(0.0, next_poll - time.monotonic()))
                if self._stopping and not self._jobs:
                    break
                if not self._jobs and time.monotonic() < next_poll:
                    continue  # spurious wake-up
                job = self._jobs.pop(next(iter(self._jobs))) if self._jobs else None
                self._busy = True
            try:
                if job:
                    job()
                else:
                    next_poll = time.monotonic() + _POLL_SECONDS
                    self._poll()
            except Exception:  # a worker must survive any driver bug
                log.exception("unexpected error in %s", self.name)
            with self._cond:
                self._busy = False
                self._ready = self._ready or job is None
                self._cond.notify_all()
        if com:
            com()

    def flush(self, timeout: float) -> bool:
        with self._cond:
            return self._cond.wait_for(
                lambda: self._ready and not self._jobs and not self._busy, timeout)

    def stop(self) -> None:
        with self._cond:
            self._stopping = True
            self._cond.notify_all()


def _com_initialize() -> Callable[[], None] | None:
    if sys.platform != "win32":
        return None
    try:
        import comtypes

        comtypes.CoInitialize()
        return comtypes.CoUninitialize
    except (ImportError, OSError) as exc:
        log.warning("COM initialisation failed: %s", exc)
        return None


class ActionDispatcher:
    """Executes actions and mirrors the real system state.

    ``volume``, ``muted`` and ``brightness`` are ``None`` while unknown or unsupported.
    """

    def __init__(self, backends: Backends, brightness_minimum: int = 10) -> None:
        self._backends = backends
        self.simulated = backends.simulated
        self._minimum = brightness_minimum
        self.volume: int | None = None
        self.muted: bool | None = None
        self.brightness: int | None = None
        self.audio_error = ""
        self.brightness_error = ""
        self.screen_locked = False
        self._feedback: queue.SimpleQueue[Feedback] = queue.SimpleQueue()
        self._main = _Worker("actions", self._poll_main)
        self._slow = _Worker("brightness", self._poll_brightness)

    def start(self) -> None:
        self._main.start()
        self._slow.start()

    def stop(self) -> None:
        for worker in (self._main, self._slow):
            worker.stop()
        self._main.join(2.0)
        self._slow.join(0.5)  # may be stuck in a slow driver; it is a daemon thread

    def flush(self, timeout: float = 5.0) -> bool:
        """Wait for queued work (tests and video mode)."""
        return self._main.flush(timeout) and self._slow.flush(timeout)

    def feedback(self) -> list[Feedback]:
        items = []
        while not self._feedback.empty():
            items.append(self._feedback.get())
        return items

    # -- requests from the UI thread ------------------------------------------
    def set_volume(self, level: int) -> None:
        level = max(0, min(100, level))
        self._main.submit(lambda: self._run("volume", lambda: self._set_volume(level)), "volume")

    def execute(self, action: str, brightness_step: int = 10) -> None:
        """Run any action other than ``volume``."""
        if action in ("brightness_up", "brightness_down"):
            delta = brightness_step if action == "brightness_up" else -brightness_step
            self._slow.submit(lambda: self._run(action, lambda: self._step_brightness(delta)))
        elif action == "mute":
            self._main.submit(lambda: self._run(action, self._toggle_mute))
        elif action == "lock_screen":
            self._main.submit(lambda: self._run(action, self._backends.system.lock))
        else:
            key = KEYS[action]
            self._main.submit(
                lambda: self._run(action, lambda: self._backends.system.press(key)))

    # -- worker side -----------------------------------------------------------
    def _run(self, action: str, call: Callable[[], int | bool | None]) -> None:
        try:
            result = Feedback(action, True, call())
            log.info("action %s ok (%s)", action, result.value)
        except BackendError as exc:
            result = Feedback(action, False, detail=str(exc))
            log.warning("action %s failed: %s", action, exc)
        self._feedback.put(result)

    def _set_volume(self, level: int) -> int:
        self._backends.audio.set_volume(level)
        self.volume = self._backends.audio.get_volume()
        return self.volume

    def _toggle_mute(self) -> bool:
        self._backends.audio.set_mute(not self._backends.audio.get_mute())
        self.muted = self._backends.audio.get_mute()
        return self.muted

    def _step_brightness(self, delta: int) -> int:
        current = self._backends.brightness.get()
        target = max(self._minimum, min(100, current + delta))
        if target != current:
            self._backends.brightness.set(target)
        self.brightness = self._backends.brightness.get()
        return self.brightness

    def _poll_main(self) -> None:
        self.screen_locked = self._backends.system.is_locked()
        try:
            self.volume = self._backends.audio.get_volume()
            self.muted = self._backends.audio.get_mute()
            self.audio_error = ""
        except BackendError as exc:
            if not self.audio_error:
                log.warning("audio state: %s", exc)
            self.volume = self.muted = None
            self.audio_error = str(exc)

    def _poll_brightness(self) -> None:
        try:
            self.brightness = self._backends.brightness.get()
            self.brightness_error = ""
        except BackendError as exc:
            if not self.brightness_error:
                log.warning("brightness state: %s", exc)
            self.brightness = None
            self.brightness_error = str(exc)
