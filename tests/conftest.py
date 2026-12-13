"""Shared fixtures: synthetic hands, scripted sources and isolated storage."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np
import pytest

from gestureos.actions.dispatcher import ActionDispatcher
from gestureos.actions.fallback import simulated_backends
from gestureos.camera import FINISHED, RUNNING, Frame, VideoFile
from gestureos.storage.db import Storage

ASSETS = Path(__file__).parent / "assets"

# Right hand seen from the palm side, fingers up, palm length 1, y pointing down.
_BASES = {"index": -0.30, "middle": -0.05, "ring": 0.18, "pinky": 0.40}


def make_hand(fingers: str, *, rotation: float = 0.0, scale: float = 100.0, mirror: bool = False,
              pinch: bool = False, noise: float = 0.0) -> np.ndarray:
    """21 x 2 landmarks. ``fingers`` holds the open ones among t, i, m, r, p."""
    points = np.zeros((21, 2))
    if pinch:
        points[1:5] = [(-0.30, -0.22), (-0.48, -0.50), (-0.58, -0.78), (-0.60, -1.02)]
    elif "t" in fingers:
        points[1:5] = [(-0.32, -0.20), (-0.60, -0.42), (-0.85, -0.58), (-1.05, -0.72)]
    else:
        points[1:5] = [(-0.28, -0.22), (-0.42, -0.50), (-0.28, -0.70), (-0.08, -0.74)]
    for start, (name, x) in zip((5, 9, 13, 17), _BASES.items(), strict=True):
        if name == "index" and pinch:
            column = [(x, -0.98), (x - 0.12, -1.36), (x - 0.28, -1.32), (x - 0.31, -1.08)]
        elif name[0] in fingers:
            column = [(x, -0.98), (x, -1.38), (x, -1.64), (x, -1.86)]
        else:
            column = [(x, -0.98), (x, -1.26), (x, -1.02), (x, -0.80)]
        points[start:start + 4] = column
    if mirror:
        points[:, 0] *= -1
    angle = np.deg2rad(rotation)
    points = points @ np.array([[np.cos(angle), np.sin(angle)], [-np.sin(angle), np.cos(angle)]])
    if noise:
        points += np.random.default_rng(1).normal(0, noise, points.shape)
    return points * scale + 300


class ListSource:
    """Frame source made of in-memory images."""

    def __init__(self, images: list[np.ndarray], fps: float = 12.0) -> None:
        self.images, self.fps = images, fps
        self.index = 0
        self.status = RUNNING

    def read(self, timeout: float) -> Frame | None:
        if self.index >= len(self.images):
            self.status = FINISHED
            return None
        self.index += 1
        return Frame(self.images[self.index - 1], (self.index - 1) / self.fps)

    def now(self) -> float:
        return self.index / self.fps

    def close(self) -> None:
        pass


def video_frames(name: str, start: float = 0.0, end: float = 1e9) -> list[np.ndarray]:
    source = VideoFile(ASSETS / name)
    frames = []
    while (frame := source.read(0)) is not None:
        if start <= frame.t < end:
            frames.append(frame.image)
    source.close()
    return frames


def image(name: str) -> np.ndarray:
    picture = cv2.imread(str(ASSETS / name))
    assert picture is not None
    return picture


@pytest.fixture
def storage(tmp_path: Path):
    db = Storage(tmp_path / "data")
    yield db
    db.close()


@pytest.fixture
def dispatcher():
    worker = ActionDispatcher(simulated_backends())
    worker.start()
    assert worker.flush()
    yield worker
    worker.stop()


@pytest.fixture
def typed() -> Callable[[str], list[int]]:
    """Key codes for a text followed by ENTER."""
    return lambda text: [ord(c) for c in text] + [13]
