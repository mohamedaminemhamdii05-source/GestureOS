"""Challenge-response liveness: blink and head turn, measured on face landmarks."""

from __future__ import annotations

import random
from dataclasses import dataclass

import cv2
import numpy as np

from ..paths import FACE_MESH_MODEL, load_model

BLINK, TURN_LEFT, TURN_RIGHT = "blink", "turn_left", "turn_right"

FRONTAL_YAW = 0.18  # |yaw| below this counts as facing the camera
# Measured: a flat photo tilted by up to 50 degrees reaches 0.46 (below 0.26 up to 35 degrees);
# a real head turn exceeds 0.6. The blink, which a photo cannot do, is always required as well.
_TURN_YAW = 0.55
# Real blinks peak between 0.5 and 0.7, open eyes stay below 0.25.
_EYE_CLOSED, _EYE_OPEN = 0.42, 0.3
_MAX_CLOSED = 1.0  # longer than this is "eyes shut", not a blink


@dataclass(frozen=True)
class FaceMetrics:
    """``yaw`` is positive when the user turns towards the right of the mirrored image."""

    yaw: float
    eye_closed: float  # 0 = open, 1 = closed (least closed eye)


class FaceMeter:
    """Extracts :class:`FaceMetrics` with MediaPipe's Face Landmarker."""

    def __init__(self) -> None:
        from mediapipe.tasks.python import BaseOptions, vision

        self._last_ts = -1
        self._landmarker = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=load_model(FACE_MESH_MODEL)),
            running_mode=vision.RunningMode.VIDEO, num_faces=1, output_face_blendshapes=True))

    def measure(self, mirrored_bgr: np.ndarray, t: float) -> FaceMetrics | None:
        import mediapipe as mp

        self._last_ts = max(self._last_ts + 1, int(t * 1000))
        rgb = cv2.cvtColor(mirrored_bgr, cv2.COLOR_BGR2RGB)
        result = self._landmarker.detect_for_video(
            mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), self._last_ts)
        if not result.face_landmarks or not result.face_blendshapes:
            return None
        height, width = mirrored_bgr.shape[:2]
        points = np.array([(p.x * width, p.y * height) for p in result.face_landmarks[0]])
        shapes = {c.category_name: c.score for c in result.face_blendshapes[0]}
        return FaceMetrics(yaw_ratio(points),
                           min(shapes["eyeBlinkLeft"], shapes["eyeBlinkRight"]))

    def close(self) -> None:
        self._landmarker.close()


def yaw_ratio(points: np.ndarray) -> float:
    """Asymmetry of the nose between both face edges, along the eye axis.

    Tilting a flat photo shrinks both halves almost alike; a real, three-dimensional head
    moves its nose relative to its cheeks, which changes the ratio much more.
    """
    nose, edge_a, edge_b = points[1], points[234], points[454]
    eye_a, eye_b = points[33], points[263]
    axis = eye_b - eye_a
    axis = axis / max(float(np.linalg.norm(axis)), 1e-9)
    left, right = float((nose - edge_a) @ axis), float((edge_b - nose) @ axis)
    total = left + right
    return float(np.clip((left - right) / total, -3.0, 3.0)) if abs(total) > 1e-6 else 0.0


def random_challenges(count: int, rng: random.Random | None = None) -> list[str]:
    """Unpredictable sequence holding at least one blink and one head turn."""
    rng = rng or random.SystemRandom()
    steps = [BLINK, rng.choice((TURN_LEFT, TURN_RIGHT))]
    steps += [rng.choice((BLINK, TURN_LEFT, TURN_RIGHT)) for _ in range(count - 2)]
    rng.shuffle(steps)
    return steps


class LivenessChecker:
    """Follows one sequence of challenges. Each must start facing the camera, eyes open."""

    def __init__(self, steps: list[str]) -> None:
        self.steps = steps
        self.index = 0
        self._ready = False
        self._closed_since: float | None = None

    @property
    def current(self) -> str | None:
        return self.steps[self.index] if self.index < len(self.steps) else None

    @property
    def done(self) -> bool:
        return self.index >= len(self.steps)

    @property
    def prompt(self) -> str:
        """Translation key of what the user must do now."""
        return (self.current or "confirming") if self._ready else "face_front"

    def update(self, metrics: FaceMetrics, t: float) -> None:
        step = self.current
        if step is None:
            return
        frontal = abs(metrics.yaw) < FRONTAL_YAW
        if not self._ready:
            self._ready = frontal and metrics.eye_closed < _EYE_OPEN
            return
        if step == BLINK:
            if not frontal:
                self._closed_since = None
                self._ready = False
            elif metrics.eye_closed > _EYE_CLOSED:
                if self._closed_since is None:
                    self._closed_since = t
            elif metrics.eye_closed < _EYE_OPEN and self._closed_since is not None:
                blinked = t - self._closed_since <= _MAX_CLOSED
                self._closed_since = None
                if blinked:
                    self._next()
        elif (metrics.yaw > _TURN_YAW) if step == TURN_RIGHT else (metrics.yaw < -_TURN_YAW):
            self._next()

    def _next(self) -> None:
        self.index += 1
        self._ready = False
        self._closed_since = None
