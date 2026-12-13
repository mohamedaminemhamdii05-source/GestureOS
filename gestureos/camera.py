"""Frame sources: a live camera with automatic reconnection, and video files."""

from __future__ import annotations

import logging
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

log = logging.getLogger(__name__)

OPENING, RUNNING, LOST, FINISHED = "opening", "running", "lost", "finished"
_RETRY_SECONDS = 2.0


@dataclass(frozen=True)
class Frame:
    image: np.ndarray  # BGR, not mirrored
    t: float  # seconds, increasing


class CameraError(RuntimeError):
    """The source cannot be opened."""


class FrameSource(Protocol):
    status: str

    def read(self, timeout: float) -> Frame | None:
        """Next unseen frame, or None (see ``status``)."""

    def now(self) -> float:
        """Current time on the same clock as ``Frame.t``."""

    def close(self) -> None: ...


def open_capture(index: int, width: int, height: int) -> cv2.VideoCapture | None:
    """Open a camera with the first backend that really delivers a picture."""
    apis = [cv2.CAP_DSHOW, cv2.CAP_MSMF] if sys.platform == "win32" else [cv2.CAP_ANY]
    for api in apis:
        capture = cv2.VideoCapture(index, api)
        if capture.isOpened():
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
            capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            for _ in range(10):  # the first reads may fail while the sensor starts
                if capture.read()[0]:
                    return capture
                time.sleep(0.05)
        capture.release()
    return None


class Camera:
    """Captures in a thread and keeps only the latest frame, so latency never builds up."""

    def __init__(self, index: int, width: int, height: int) -> None:
        self._settings = (index, width, height)
        self.status = OPENING
        self._frame: Frame | None = None
        self._cond = threading.Condition()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="camera", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            capture = None
            try:
                capture = open_capture(*self._settings)
                if capture is not None:
                    log.info("camera %d opened", self._settings[0])
                    self._capture_loop(capture)
            except cv2.error as exc:
                log.warning("camera error: %s", exc)
            finally:
                if capture is not None:
                    capture.release()
            if not self._stop.is_set():
                if self.status != LOST:
                    log.warning("camera %d unavailable, retrying", self._settings[0])
                self.status = LOST
                self._stop.wait(_RETRY_SECONDS)

    def _capture_loop(self, capture: cv2.VideoCapture) -> None:
        failures = 0
        while not self._stop.is_set():
            ok, image = capture.read()
            if not ok:
                failures += 1
                if failures >= 15:
                    return
                self._stop.wait(0.03)
                continue
            failures = 0
            with self._cond:
                self._frame = Frame(image, time.monotonic())
                self.status = RUNNING
                self._cond.notify_all()

    def read(self, timeout: float) -> Frame | None:
        with self._cond:
            self._cond.wait_for(lambda: self._frame is not None, timeout)
            frame, self._frame = self._frame, None
            return frame

    def now(self) -> float:
        return time.monotonic()

    def close(self) -> None:
        self._stop.set()
        self._thread.join(3.0)


class VideoFile:
    """Reads a file frame by frame. Time is the video's own, so runs are reproducible."""

    def __init__(self, path: Path, realtime: bool = False) -> None:
        self._capture = cv2.VideoCapture(str(path))
        if not self._capture.isOpened():
            raise CameraError(f"cannot read video: {path}")
        fps = self._capture.get(cv2.CAP_PROP_FPS)
        self._period = 1 / fps if 1 <= fps <= 240 else 1 / 30
        self._realtime = realtime
        self._started = time.monotonic()
        self._index = 0
        self.status = RUNNING

    def read(self, timeout: float) -> Frame | None:
        ok, image = self._capture.read()
        if not ok:
            self.status = FINISHED
            return None
        t = self._index * self._period
        self._index += 1
        if self._realtime:
            time.sleep(max(0.0, self._started + t - time.monotonic()))
        return Frame(image, t)

    def now(self) -> float:
        return self._index * self._period

    def close(self) -> None:
        self._capture.release()
