"""Login attempts, lockout and session lifetime. No camera, GUI or clock in here."""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from ..config import AuthConfig
from ..storage.db import Storage
from .face_recognizer import TemplateMatcher
from .liveness import FRONTAL_YAW, FaceMetrics, LivenessChecker, random_challenges

_MATCHES_NEEDED = 3  # consecutive frontal matches, before and after the challenges
_MISMATCHES_ALLOWED = 5  # consecutive frontal frames that look like nobody known
_MAX_GAP = 0.4  # seconds without the face that end an attempt
_MAX_JUMP = 0.6  # face movement between two frames, in face widths
_UNCLEAR_LIMIT = 60.0  # how long a turned-away face may keep the session alive


@dataclass(frozen=True)
class FaceInput:
    """The single face of one frame."""

    center: tuple[float, float]
    width: float
    metrics: FaceMetrics
    embedding: np.ndarray | None  # None when it was not computed for this frame


class Lockout:
    """Exponential back-off stored in the database, so restarting does not reset it."""

    def __init__(self, storage: Storage, scope: str, config: AuthConfig,
                 now: Callable[[], float] = time.time) -> None:
        self._storage, self._scope, self._cfg, self._now = storage, scope, config, now

    def remaining(self) -> float:
        _, until = self._storage.get_lockout(self._scope)
        if until <= 0:
            return 0.0
        # If the clock was set back, never wait for longer than the longest lockout.
        return min(max(0.0, until - self._now()), self._cfg.lockout_max)

    def failure(self) -> float:
        """Record a failure and return the lockout duration that follows (0 if none)."""
        failures, _ = self._storage.get_lockout(self._scope)
        failures += 1
        extra = failures - self._cfg.max_failures
        delay = (min(self._cfg.lockout_base * 2.0 ** min(extra, 30), self._cfg.lockout_max)
                 if extra >= 0 else 0.0)
        self._storage.set_lockout(self._scope, failures, self._now() + delay if delay else 0.0)
        return delay

    def success(self) -> None:
        self._storage.set_lockout(self._scope, 0, 0.0)


class LoginAttempt:
    """Identity -> challenges -> same identity again.

    ``status`` is "searching", "identifying", "challenge", "confirming", "accepted" or
    "rejected" (see ``reason``). Losing the face, a sudden jump or a second person resets the
    attempt, which prevents swapping a photo and a real face between two steps.
    """

    def __init__(self, matcher: TemplateMatcher, config: AuthConfig,
                 challenges: Callable[[int], list[str]] = random_challenges) -> None:
        self._matcher, self._cfg, self._challenges = matcher, config, challenges
        self.status = "searching"
        self.reason = ""
        self.user: str | None = None
        self.hint = ""
        self._started: float | None = None
        self._restart()

    def _restart(self) -> None:
        self.liveness = LivenessChecker(self._challenges(self._cfg.liveness_steps))
        self.status = "searching"
        self.user = None
        self._matches = 0
        self._mismatches = 0
        self._last: tuple[float, tuple[float, float], float] | None = None

    @property
    def finished(self) -> bool:
        return self.status in ("accepted", "rejected")

    def remaining(self, t: float) -> float:
        started = t if self._started is None else self._started
        return max(0.0, self._cfg.attempt_timeout - (t - started))

    def update(self, t: float, faces: int, face: FaceInput | None) -> None:
        """Process one frame. ``faces`` is the number of people visible."""
        if self.finished:
            return
        # The clock starts with the first face, so an empty room is never a failed login.
        if self._started is not None and self.remaining(t) <= 0:
            self._reject("timeout")
            return
        if faces > 1:
            self._restart()
            self.hint = "one_person"
            return
        if face is None:
            if self._last and t - self._last[0] > _MAX_GAP:
                self._restart()
            if faces == 0 and self._last is None:
                self.hint = "look_camera"
            return
        if self._started is None:
            self._started = t
        if self._last:
            last_t, (x, y), width = self._last
            jump = math.hypot(face.center[0] - x, face.center[1] - y)
            if t - last_t > _MAX_GAP or jump > _MAX_JUMP * max(width, face.width):
                self._restart()
        self._last = (t, face.center, face.width)
        self.hint = ""
        self._identity(face)
        if self.finished:
            return
        if self.status == "challenge":
            self.liveness.update(face.metrics, t)
            if self.liveness.done:
                self.status = "confirming"
                self._matches = 0

    def _identity(self, face: FaceInput) -> None:
        if self.status == "searching":
            self.status = "identifying"
        # Embeddings are only reliable on a frontal face with open eyes.
        if abs(face.metrics.yaw) >= FRONTAL_YAW:
            if self.status != "challenge":
                self.hint = "look_straight"
            return
        if face.embedding is None or face.metrics.eye_closed > 0.5:
            return
        if self.user is None:
            name, score = self._matcher.best(face.embedding)
        else:
            name, score = self.user, self._matcher.score(self.user, face.embedding)
        if score < self._cfg.similarity_threshold:
            self._matches = 0
            self._mismatches += 1
            if self._mismatches >= _MISMATCHES_ALLOWED:
                self._reject("unknown_face")
            return
        self._mismatches = 0
        self.user = name
        self._matches += 1
        if self._matches >= _MATCHES_NEEDED:
            if self.status == "identifying":
                self.status = "challenge"
            elif self.status == "confirming":
                self.status = "accepted"

    def _reject(self, reason: str) -> None:
        self.status = "rejected"
        self.reason = reason


class Session:
    """Decides when an authenticated user must log in again."""

    def __init__(self, user: str, t: float, config: AuthConfig) -> None:
        self.user = user
        self._cfg = config
        self._start = self._activity = self._presence = self._recognised = t
        self._strangers = 0

    def activity(self, t: float) -> None:
        """The user performed a gesture."""
        self._activity = max(self._activity, t)

    def presence(self, t: float, seen: str) -> None:
        """Result of a periodic check: "user", "stranger", "unclear" or "nobody"."""
        if seen == "user":
            self._presence = self._recognised = t
            self._strangers = 0
        elif seen == "stranger":
            self._strangers += 1
        elif seen == "unclear" and t - self._recognised < _UNCLEAR_LIMIT:
            self._presence = t  # somebody looking sideways, e.g. at a second screen

    def expired(self, t: float) -> str | None:
        """Reason to lock, or None."""
        if t - self._start > self._cfg.session_max:
            return "session_max"
        if t - self._activity > self._cfg.idle_timeout:
            return "idle"
        if self._strangers >= 3:
            return "other_person"
        if t - self._presence > self._cfg.away_timeout:
            return "away"
        return None
