"""The application window, and a headless replacement."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

import cv2
import numpy as np

TITLE = "GestureOS"
ENTER, ESC, BACKSPACE, SPACE = 13, 27, 8, 32


class Window(Protocol):
    closed: bool

    def show(self, image: np.ndarray) -> int | None:
        """Display an image and return the key pressed since the last call, if any."""

    def destroy(self) -> None: ...


class CvWindow:
    def __init__(self) -> None:
        self.closed = False
        self._shown = False

    def show(self, image: np.ndarray) -> int | None:
        if not self._shown:
            cv2.namedWindow(TITLE, cv2.WINDOW_AUTOSIZE)
        elif cv2.getWindowProperty(TITLE, cv2.WND_PROP_VISIBLE) < 1:
            self.closed = True  # the user clicked on the X button
            return None
        self._shown = True
        cv2.imshow(TITLE, image)
        key = cv2.waitKey(1)
        return None if key < 0 else key & 0xFF

    def destroy(self) -> None:
        cv2.destroyAllWindows()


class HeadlessWindow:
    """For ``--headless`` and the tests: ``keys`` supplies scripted key presses."""

    def __init__(self, keys: Callable[[], int | None] | None = None) -> None:
        self.closed = False
        self.frames = 0
        self.last: np.ndarray | None = None
        self._keys = keys

    def show(self, image: np.ndarray) -> int | None:
        self.frames += 1
        self.last = image
        return self._keys() if self._keys else None

    def destroy(self) -> None:
        self.closed = True
