"""Collects several good, mutually consistent face samples."""

from __future__ import annotations

import cv2
import numpy as np

from .face_recognizer import Face, FaceRecognizer
from .liveness import FRONTAL_YAW, FaceMetrics

SAMPLES = 6
_INTERVAL = 0.4  # seconds between samples, so that they differ slightly
_MIN_WIDTH = 0.12  # face width as a share of the image width
_MIN_SHARPNESS = 35.0  # variance of the Laplacian on the 112 x 112 crop
_BRIGHTNESS = (50.0, 215.0)
_MIN_CONTRAST = 18.0
_MIN_CONSISTENCY = 0.5


def quality_problem(aligned: np.ndarray, face: Face, image_width: int,
                    metrics: FaceMetrics | None) -> str | None:
    """Translation key of the first problem found, or None when the sample is usable."""
    if face.width < _MIN_WIDTH * image_width:
        return "too_far"
    gray = cv2.cvtColor(aligned, cv2.COLOR_BGR2GRAY)
    mean, deviation = float(gray.mean()), float(gray.std())
    if mean < _BRIGHTNESS[0]:
        return "too_dark"
    if mean > _BRIGHTNESS[1]:
        return "too_bright"
    if deviation < _MIN_CONTRAST or cv2.Laplacian(gray, cv2.CV_64F).var() < _MIN_SHARPNESS:
        return "blurry"
    if metrics is None or abs(metrics.yaw) > FRONTAL_YAW:
        return "look_straight"
    if metrics.eye_closed > 0.5:
        return "open_eyes"
    return None


class Enrollment:
    """Feed frames until ``done``; ``embeddings`` is then ready to be stored."""

    def __init__(self, recognizer: FaceRecognizer) -> None:
        self._recognizer = recognizer
        self._samples: list[np.ndarray] = []
        self._last_sample = -1e9
        self.hint = "look_camera"

    @property
    def count(self) -> int:
        return len(self._samples)

    @property
    def done(self) -> bool:
        return self.count >= SAMPLES

    @property
    def embeddings(self) -> np.ndarray:
        return np.stack(self._samples)

    def update(self, t: float, image: np.ndarray, faces: list[Face],
               metrics: FaceMetrics | None) -> None:
        if self.done:
            return
        if len(faces) != 1:
            self.hint = "one_person" if faces else "look_camera"
            return
        aligned = self._recognizer.align(image, faces[0])
        problem = quality_problem(aligned, faces[0], image.shape[1], metrics)
        self.hint = problem or "hold_still"
        if problem or t - self._last_sample < _INTERVAL:
            return
        embedding = self._recognizer.embed(aligned)
        if self._samples and float(np.mean(self._samples, axis=0) @ embedding) < _MIN_CONSISTENCY:
            # Somebody else took the place: start again rather than mix two people.
            self._samples.clear()
        self._samples.append(embedding)
        self._last_sample = t
