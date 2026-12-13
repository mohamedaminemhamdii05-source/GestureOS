"""Static hand-pose classification from the 21 MediaPipe landmarks.

Every measurement is a ratio of distances, so the result does not depend on the position,
size, in-plane rotation or side (left/right) of the hand.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

WRIST, THUMB_TIP, INDEX_MCP, INDEX_TIP, MIDDLE_MCP, PINKY_MCP = 0, 4, 5, 8, 9, 17
_CHAINS = {"index": (5, 6, 7, 8), "middle": (9, 10, 11, 12),
           "ring": (13, 14, 15, 16), "pinky": (17, 18, 19, 20)}
FINGERS = ("thumb", "index", "middle", "ring", "pinky")

# Hysteresis: a finger must pass the first value to open and drop under the second to close.
_FINGER_OPEN, _FINGER_CLOSE = 0.62, 0.48
_THUMB_OPEN, _THUMB_CLOSE = 0.62, 0.50
_PINCH_ON, _PINCH_OFF = 0.28, 0.40
_PINCH_MAX_INDEX = 0.9  # the index is bent in an OK sign

_POSES: dict[tuple[int, ...], str] = {
    (0, 1, 0, 0, 0): "index_up",
    (0, 1, 1, 0, 0): "two_fingers",
    (0, 1, 1, 1, 0): "three_fingers",
    (0, 0, 0, 0, 0): "fist",
    (1, 0, 0, 0, 1): "call_me",
    (1, 1, 1, 1, 1): "open_palm",
    (0, 1, 1, 1, 1): "open_palm",
}


@dataclass(frozen=True)
class HandMetrics:
    """Openness of each finger (about 0 = folded, 1 = straight) and thumb-index distance."""

    openness: dict[str, float]
    pinch: float


def measure(points: np.ndarray) -> HandMetrics | None:
    """Compute the metrics from a ``21 x 2`` or ``21 x 3`` array in isotropic units."""
    if points.shape[0] != 21 or not np.isfinite(points).all():
        return None

    def dist(a: int, b: int) -> float:
        return float(np.linalg.norm(points[a] - points[b]))

    palm = max(dist(WRIST, MIDDLE_MCP), dist(INDEX_MCP, PINKY_MCP))
    if palm < 1e-6:
        return None
    openness = {}
    for name, (mcp, pip, dip, tip) in _CHAINS.items():
        length = dist(mcp, pip) + dist(pip, dip) + dist(dip, tip)
        straight = dist(mcp, tip) / length if length > 1e-6 else 0.0
        # A folded finger brings the tip back towards the wrist.
        reach = (dist(WRIST, tip) - dist(WRIST, pip)) / max(dist(pip, tip), 1e-6)
        openness[name] = float(np.clip(0.5 * straight + 0.5 * reach, 0.0, 1.0))
    # Thumb: away from the rest of the hand when its tip is far from the index and pinky bases.
    spread = min(dist(THUMB_TIP, INDEX_MCP) / palm,
                 dist(THUMB_TIP, PINKY_MCP) / (palm * 1.6))
    openness["thumb"] = float(np.clip(spread, 0.0, 1.0))
    # Measured in the image plane: the estimated depth is too noisy for touching fingertips.
    gap = float(np.linalg.norm(points[THUMB_TIP, :2] - points[INDEX_TIP, :2]))
    return HandMetrics(openness, gap / palm)


class PoseClassifier:
    """Maps metrics to a pose name; keeps per-finger state for hysteresis."""

    def __init__(self) -> None:
        self._open: dict[str, bool] = {}
        self._pinched = False

    def reset(self) -> None:
        self._open.clear()
        self._pinched = False

    def classify(self, points: np.ndarray) -> str:
        """Return a pose name or ``"unknown"``."""
        metrics = measure(points)
        if metrics is None:
            return "unknown"
        for finger in FINGERS:
            high, low = ((_THUMB_OPEN, _THUMB_CLOSE) if finger == "thumb"
                         else (_FINGER_OPEN, _FINGER_CLOSE))
            was_open = self._open.get(finger)
            limit = (high + low) / 2 if was_open is None else (low if was_open else high)
            self._open[finger] = metrics.openness[finger] > limit
        self._pinched = metrics.pinch < (_PINCH_OFF if self._pinched else _PINCH_ON)
        bent = metrics.openness["index"] < _PINCH_MAX_INDEX
        if self._pinched and bent and all(self._open[f] for f in ("middle", "ring", "pinky")):
            return "ok_sign"
        return _POSES.get(tuple(int(self._open[f]) for f in FINGERS), "unknown")
