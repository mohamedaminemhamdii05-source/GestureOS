"""Face detection (YuNet), embeddings (SFace) and template matching. Runs offline on the CPU."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from ..paths import FACE_DETECTOR_MODEL, FACE_EMBEDDER_MODEL, load_model

# Measured on real footage: at 320 px or with a score of 0.8 the face is lost while the head turns,
# which would make the liveness check impossible to pass.
_DETECTION_WIDTH = 640
_DETECTION_SCORE = 0.6


@dataclass(frozen=True)
class Face:
    """A detected face; ``raw`` is YuNet's 15-value row in full-frame pixels."""

    raw: np.ndarray

    @property
    def box(self) -> tuple[int, int, int, int]:
        x, y, w, h = self.raw[:4]
        return int(x), int(y), int(w), int(h)

    @property
    def center(self) -> tuple[float, float]:
        return float(self.raw[0] + self.raw[2] / 2), float(self.raw[1] + self.raw[3] / 2)

    @property
    def width(self) -> float:
        return float(self.raw[2])

    @property
    def frontal(self) -> bool:
        """Cheap estimate from YuNet's eye and nose points."""
        eye_a, eye_b, nose = self.raw[4:6], self.raw[6:8], self.raw[8:10]
        axis = eye_b - eye_a
        position = float((nose - eye_a) @ axis) / max(float(axis @ axis), 1e-6)
        return 0.3 < position < 0.7


class FaceRecognizer:
    """Wraps both OpenCV models."""

    def __init__(self) -> None:
        self._detector = cv2.FaceDetectorYN.create(
            "onnx", np.frombuffer(load_model(FACE_DETECTOR_MODEL), np.uint8),
            np.empty(0, np.uint8), (_DETECTION_WIDTH, _DETECTION_WIDTH), _DETECTION_SCORE)
        self._embedder = cv2.FaceRecognizerSF.create(
            "onnx", np.frombuffer(load_model(FACE_EMBEDDER_MODEL), np.uint8),
            np.empty(0, np.uint8))

    def detect(self, bgr: np.ndarray) -> list[Face]:
        """Return the faces, largest first."""
        scale = min(1.0, _DETECTION_WIDTH / bgr.shape[1])
        small = cv2.resize(bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        self._detector.setInputSize((small.shape[1], small.shape[0]))
        _, rows = self._detector.detect(small)
        if rows is None:
            return []
        to_full = np.array([1 / scale] * 14 + [1.0], np.float32)  # 14 coordinates, 1 score
        rows = rows * to_full
        return [Face(row) for row in sorted(rows, key=lambda r: -r[2] * r[3])]

    def align(self, bgr: np.ndarray, face: Face) -> np.ndarray:
        """112 x 112 upright crop."""
        return self._embedder.alignCrop(bgr, face.raw)

    def embed(self, aligned: np.ndarray) -> np.ndarray:
        """128-dimension unit vector."""
        vector = self._embedder.feature(aligned).flatten().astype(np.float32)
        return vector / max(float(np.linalg.norm(vector)), 1e-9)


class TemplateMatcher:
    """Compares an embedding with the mean template of every user."""

    def __init__(self, templates: dict[str, np.ndarray]) -> None:
        self.names = sorted(templates)
        means = [templates[name].mean(axis=0) for name in self.names]
        self._means = np.stack([m / max(float(np.linalg.norm(m)), 1e-9) for m in means]
                               ) if means else np.empty((0, 128), np.float32)

    def best(self, embedding: np.ndarray) -> tuple[str | None, float]:
        """Closest user and cosine similarity, regardless of any threshold."""
        if not self.names:
            return None, -1.0
        scores = self._means @ embedding
        index = int(np.argmax(scores))
        return self.names[index], float(scores[index])

    def score(self, name: str, embedding: np.ndarray) -> float:
        if name not in self.names:
            return -1.0
        return float(self._means[self.names.index(name)] @ embedding)
