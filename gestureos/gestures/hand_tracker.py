"""MediaPipe hand landmark detection (Tasks API)."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from ..paths import HAND_MODEL, load_model


@dataclass(frozen=True)
class HandObservation:
    """One detected hand, in the mirrored image shown to the user."""

    pixels: np.ndarray  # 21 x 2, in pixels
    shape: np.ndarray  # 21 x 3, isotropic, used for classification
    side: str  # "left" or "right": the user's own hand
    image_size: tuple[int, int]  # width, height


class HandTracker:
    """Returns the most confident hand, optionally restricted to one side."""

    def __init__(self, side: str = "any") -> None:
        from mediapipe.tasks.python import BaseOptions, vision

        self._side = side
        self._last_ts = -1
        options = vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=load_model(HAND_MODEL)),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=1 if side == "any" else 2,
            min_hand_detection_confidence=0.6,
            min_hand_presence_confidence=0.6,
            min_tracking_confidence=0.6,
        )
        self._landmarker = vision.HandLandmarker.create_from_options(options)

    def detect(self, mirrored_bgr: np.ndarray, t: float) -> HandObservation | None:
        """Detect in a mirrored BGR frame captured at ``t`` seconds (increasing)."""
        import mediapipe as mp

        # MediaPipe requires strictly increasing integer milliseconds.
        self._last_ts = max(self._last_ts + 1, int(t * 1000))
        rgb = cv2.cvtColor(mirrored_bgr, cv2.COLOR_BGR2RGB)
        result = self._landmarker.detect_for_video(
            mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), self._last_ts)
        height, width = mirrored_bgr.shape[:2]
        best: HandObservation | None = None
        best_score = 0.0
        for hand, sides in zip(result.hand_landmarks, result.handedness, strict=True):
            # The model names the hand as if the image were not mirrored; ours is.
            side = "left" if sides[0].category_name.lower() == "right" else "right"
            if self._side not in ("any", side) or sides[0].score <= best_score:
                continue
            # z uses the same scale as x: multiply both by the width.
            shape = np.array([(p.x * width, p.y * height, p.z * width) for p in hand])
            best = HandObservation(shape[:, :2], shape, side, (width, height))
            best_score = sides[0].score
        return best

    def close(self) -> None:
        self._landmarker.close()
