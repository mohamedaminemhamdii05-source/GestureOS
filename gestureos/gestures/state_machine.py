"""Turns noisy per-frame poses into deliberate commands.

All durations are in seconds and all times are supplied by the caller, so behaviour is
independent of the frame rate and fully testable.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

from ..config import Config

ACTIVATION_POSE = "ok_sign"
_LOST_GRACE = 0.25  # a hand missing for less than this is a detection glitch
_SWIPE_WINDOW = 0.45
_SWIPE_PALMS = 1.8  # distance travelled, in palm sizes
_STILL_PALMS = 0.5  # a held pose must not drift more than this while it is being held
_VOLUME_SPAN = 0.45  # share of the image height that covers 0-100 %
_VOLUME_PERIOD = 1 / 15  # at most 15 volume changes per second


@dataclass(frozen=True)
class HandInput:
    """What the state machine needs to know about the hand in one frame."""

    pose: str
    x: float  # palm centre, as a fraction of the image HEIGHT (isotropic units)
    y: float
    palm: float  # palm size, same unit


@dataclass(frozen=True)
class Command:
    """``kind`` is "enabled", "paused", "volume" (with ``value``) or "action"."""

    kind: str
    action: str = ""
    value: int = 0


class GestureController:
    """Debounce, hold, cooldown, clutch, swipe and continuous volume."""

    def __init__(self, config: Config) -> None:
        self._cfg = config
        self.enabled = False
        self.pose = "none"  # debounced pose
        self.progress = 0.0  # 0..1, progress of the current hold
        self.pending_action = ""  # action that the current hold will trigger
        self._candidate = "none"
        self._candidate_since = 0.0
        self._pose_since = 0.0
        self._consumed = False  # the current pose already triggered: release it first
        self._last_seen = -math.inf
        self._last_action = -math.inf
        self._last_repeat = -math.inf
        self._anchor: tuple[float, float] = (0.0, 0.0)
        self._track: deque[tuple[float, float, float]] = deque()
        self._volume_base: float | None = None
        self._volume_anchor = 0.0
        self._volume_now = 0.0
        self._volume_sent = 0
        self._volume_time = 0.0
        self._volume_sent_at = -math.inf

    def pause(self) -> None:
        """Disable gestures and forget the current pose."""
        self.enabled = False
        self._consumed = True
        self.progress = 0.0
        self.pending_action = ""
        self._volume_base = None
        self._track.clear()

    @property
    def last_hand_time(self) -> float:
        return self._last_seen

    def update(self, t: float, hand: HandInput | None, volume: int | None) -> list[Command]:
        """Process one frame. ``volume`` is the real system volume, None if unknown."""
        self.progress = 0.0
        self.pending_action = ""
        if hand is None:
            return self._no_hand(t)
        self._last_seen = t
        self._debounce(t, hand)
        self._track.append((t, hand.x, hand.y))
        while self._track and t - self._track[0][0] > _SWIPE_WINDOW:
            self._track.popleft()

        if self.pose == ACTIVATION_POSE:
            return self._activation(t)
        if not self.enabled or hand.pose != self.pose:
            return []  # never act while the hand is changing shape
        if self.pose == "open_palm":
            swipe = self._swipe(t, hand)
            if swipe:
                return swipe
        action = self._cfg.mapping.get(self.pose, "none")
        if action == "none":
            return []
        if action == "volume":
            return self._volume(t, hand, volume)
        if action in ("brightness_up", "brightness_down"):
            return self._repeat(t, action)
        return self._hold(t, hand, action)

    # -- helpers ---------------------------------------------------------------
    def _no_hand(self, t: float) -> list[Command]:
        if t - self._last_seen < _LOST_GRACE:
            return []
        self._set_pose("none", t)
        self._candidate = "none"
        self._track.clear()
        if self.enabled and t - self._last_seen > self._cfg.gestures.pause_after:
            self.pause()
            return [Command("paused")]
        return []

    def _set_pose(self, pose: str, t: float) -> None:
        if pose != self.pose:
            self.pose = pose
            self._pose_since = t
            self._consumed = False
            self._volume_base = None

    def _debounce(self, t: float, hand: HandInput) -> None:
        if hand.pose != self._candidate:
            self._candidate = hand.pose
            self._candidate_since = t
        if (self._candidate != self.pose
                and t - self._candidate_since >= self._cfg.gestures.stable_time):
            self._set_pose(self._candidate, t)
            self._anchor = (hand.x, hand.y)

    def _activation(self, t: float) -> list[Command]:
        self.pending_action = "pause" if self.enabled else "enable"
        if self._consumed:
            self.pending_action = ""
            return []
        self.progress = min(1.0, (t - self._pose_since) / self._cfg.gestures.activation_hold)
        if self.progress < 1.0:
            return []
        self._consumed = True
        self.enabled = not self.enabled
        return [Command("enabled" if self.enabled else "paused")]

    def _hold(self, t: float, hand: HandInput, action: str) -> list[Command]:
        if self._consumed:
            return []
        if self.pose == "open_palm":
            # The palm is also the swipe pose: only a still hand counts as held.
            moved = math.hypot(hand.x - self._anchor[0], hand.y - self._anchor[1])
            if moved > _STILL_PALMS * hand.palm:
                self._anchor = (hand.x, hand.y)
                self._pose_since = t
        self.pending_action = action
        needed = (self._cfg.gestures.lock_hold if action == "lock_screen"
                  else self._cfg.gestures.hold_time)
        self.progress = min(1.0, (t - self._pose_since) / needed)
        if self.progress < 1.0 or t - self._last_action < self._cfg.gestures.cooldown:
            return []
        self._consumed = True
        self._last_action = t
        return [Command("action", action)]

    def _repeat(self, t: float, action: str) -> list[Command]:
        self.pending_action = action
        held = t - self._pose_since
        self.progress = min(1.0, held / self._cfg.gestures.hold_time)
        if (held < self._cfg.gestures.hold_time
                or t - self._last_repeat < self._cfg.brightness.repeat_delay):
            return []
        self._last_repeat = t
        return [Command("action", action)]

    def _swipe(self, t: float, hand: HandInput) -> list[Command]:
        if t - self._last_action < self._cfg.gestures.cooldown or len(self._track) < 3:
            return []
        _, x0, y0 = min(self._track, key=lambda p: p[0])
        dx, dy = hand.x - x0, hand.y - y0
        if abs(dx) < _SWIPE_PALMS * hand.palm or abs(dx) < 2 * abs(dy):
            return []
        action = self._cfg.mapping["swipe_right" if dx > 0 else "swipe_left"]
        self._track.clear()
        self._consumed = True  # the same palm must not also trigger its held action
        if action == "none":
            return []
        self._last_action = t
        return [Command("action", action)]

    def _volume(self, t: float, hand: HandInput, volume: int | None) -> list[Command]:
        """Relative control: the hand's movement is added to the volume at pose start."""
        if volume is None:
            return []
        if self._volume_base is None:
            self._volume_base = self._volume_now = float(volume)
            self._volume_sent = volume
            self._volume_anchor = hand.y
            self._volume_time = t
            return []
        span = _VOLUME_SPAN / self._cfg.volume.sensitivity
        target = self._volume_base + (self._volume_anchor - hand.y) / span * 100
        # Moving past the end must not create a dead stroke on the way back.
        if target > 100:
            self._volume_base, self._volume_anchor, target = 100.0, hand.y, 100.0
        elif target < 0:
            self._volume_base, self._volume_anchor, target = 0.0, hand.y, 0.0
        tau = self._cfg.volume.smoothing
        alpha = 1.0 if tau <= 0 else 1 - math.exp(-(t - self._volume_time) / tau)
        self._volume_time = t
        self._volume_now += alpha * (target - self._volume_now)
        level = round(self._volume_now)
        at_end = level in (0, 100) and level != self._volume_sent
        if ((abs(self._volume_now - self._volume_sent) <= self._cfg.volume.dead_zone
                and not at_end) or level == self._volume_sent
                or t - self._volume_sent_at < _VOLUME_PERIOD):
            return []
        self._volume_sent = level
        self._volume_sent_at = t
        return [Command("volume", value=level)]
