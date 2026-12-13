from __future__ import annotations

import cv2
import numpy as np
import pytest
from conftest import video_frames

from gestureos.auth.enrollment import SAMPLES, Enrollment, quality_problem
from gestureos.auth.face_recognizer import Face, FaceRecognizer, TemplateMatcher
from gestureos.auth.liveness import (
    BLINK,
    TURN_LEFT,
    TURN_RIGHT,
    FaceMeter,
    FaceMetrics,
    LivenessChecker,
    random_challenges,
    yaw_ratio,
)
from gestureos.auth.session import FaceInput, Lockout, LoginAttempt, Session
from gestureos.config import AuthConfig

CFG = AuthConfig()
ALICE, BOB = np.eye(128, dtype=np.float32)[:2]
STRANGER = np.eye(128, dtype=np.float32)[5]
FRONT, SHUT = FaceMetrics(0, 0.1), FaceMetrics(0, 0.9)
LEFT, RIGHT = FaceMetrics(-0.6, 0.1), FaceMetrics(0.6, 0.1)


class Login:
    """Drives a LoginAttempt at 20 frames per second."""

    def __init__(self, steps=(BLINK, TURN_LEFT)):
        self.attempt = LoginAttempt(TemplateMatcher({"alice": ALICE[None], "bob": BOB[None]}),
                                    CFG, lambda _: list(steps))
        self.t = 0.0

    def show(self, metrics=FRONT, face=ALICE, frames=1, count=1, x=100.0):
        for _ in range(frames):
            self.t += 0.05
            data = FaceInput((x, 100.0), 80.0, metrics, face) if count == 1 else None
            self.attempt.update(self.t, count, data)
        return self.attempt.status


def test_accepts_the_right_person_after_both_challenges():
    login = Login()
    assert login.show(frames=4) == "challenge"
    login.show(SHUT, frames=3)
    login.show(frames=2)
    login.show(LEFT, frames=3)
    assert login.show() == "confirming"
    assert login.show(frames=4) == "accepted"
    assert login.attempt.user == "alice"


def test_c1_stranger_is_rejected():
    login = Login()
    assert login.show(face=STRANGER, frames=10) == "rejected"
    assert login.attempt.reason == "unknown_face"


def test_c6_photo_is_never_accepted():
    login = Login()
    assert login.show(frames=600) == "rejected"  # perfect match, but no blink and no turn
    assert login.attempt.reason == "timeout"


def test_wrong_direction_does_not_count():
    login = Login([TURN_LEFT, BLINK])
    login.show(frames=6)
    login.show(RIGHT, frames=10)
    assert login.attempt.liveness.index == 0


def test_photo_then_live_stranger_is_rejected():
    """Victim's photo for the identity, attacker's own face for the challenges."""
    login = Login()
    assert login.show(frames=6) == "challenge"
    login.show(face=STRANGER, frames=2)
    login.show(SHUT, face=STRANGER, frames=3)
    assert login.show(face=STRANGER, frames=10) == "rejected"


def test_swapping_faces_restarts_the_challenges():
    for trick in ({"count": 0, "frames": 12}, {"count": 2}, {"x": 400.0}):
        login = Login()
        login.show(frames=5)
        login.show(SHUT, frames=3)
        login.show(frames=3)
        assert login.attempt.liveness.index == 1
        login.show(**trick)
        assert login.attempt.liveness.index == 0, trick


def test_h10_two_people_are_refused():
    login = Login()
    assert login.show(count=2, frames=40) == "searching"
    assert login.attempt.hint == "one_person"


def test_user_cannot_change_during_the_attempt():
    login = Login()
    login.show(frames=6)
    assert login.show(face=BOB, frames=10) == "rejected"


def test_empty_room_is_not_a_failure():
    login = Login()
    assert login.show(count=0, frames=2000) == "searching"


def test_blink_rules():
    checker = LivenessChecker([BLINK])
    for t, metrics in ((0, SHUT), (1, FRONT), (1.1, SHUT), (3, FRONT)):  # shut for too long
        checker.update(metrics, t)
    assert not checker.done
    checker.update(SHUT, 3.1)
    checker.update(FRONT, 3.3)
    assert checker.done


def test_challenges_are_random_and_complete():
    seen = {tuple(random_challenges(2)) for _ in range(200)}
    assert len(seen) == 4
    for steps in (random_challenges(4) for _ in range(50)):
        assert BLINK in steps and {TURN_LEFT, TURN_RIGHT} & set(steps)


def test_h9_lockout_doubles_persists_and_resets(storage):
    now = [1000.0]
    lockout = Lockout(storage, "face", CFG, lambda: now[0])
    assert [lockout.failure() for _ in range(5)] == [0, 0, 30, 60, 120]
    again = Lockout(storage, "face", CFG, lambda: now[0])  # after a restart
    assert again.remaining() == 120
    now[0] += 121
    assert again.remaining() == 0
    for _ in range(40):
        again.failure()
    assert again.remaining() == CFG.lockout_max
    now[0] -= 1e6  # clock set back
    assert again.remaining() == CFG.lockout_max
    again.success()
    assert again.remaining() == 0 and again.failure() == 0
    assert Lockout(storage, "pin", CFG, lambda: now[0]).remaining() == 0


@pytest.mark.parametrize(("seen", "until", "reason"), [
    ("user", 100, None), ("nobody", 11, "away"), ("stranger", 7, "other_person"),
    ("unclear", 40, None), ("unclear", 80, "away")])
def test_h8_session_presence(seen, until, reason):
    session = Session("alice", 0, CFG)
    t = 0
    while t < until:
        t += 2
        session.presence(t, seen)
        if session.expired(t):
            break
    assert session.expired(t) == reason


def test_h8_idle_and_maximum_duration():
    session = Session("alice", 0, CFG)
    t = 0.0
    while not session.expired(t):
        t += 2
        session.presence(t, "user")
    assert session.expired(t) == "idle" and 300 < t < 305
    while session.expired(t) != "session_max":
        t += 2
        session.activity(t)
        session.presence(t, "user")
    assert t > CFG.session_max


# -- real models on real footage -----------------------------------------------------------

@pytest.fixture(scope="module")
def recognizer():
    return FaceRecognizer()


@pytest.fixture(scope="module")
def people():
    return {name: video_frames(f"person_{name}.mp4", 0, 3) for name in "ab"}


def embed(recognizer, frame):
    return recognizer.embed(recognizer.align(frame, recognizer.detect(frame)[0]))


def test_c1_two_real_people_do_not_match(recognizer, people):
    a = [embed(recognizer, f) for f in people["a"][::6]]
    b = [embed(recognizer, f) for f in people["b"][::6]]
    matcher = TemplateMatcher({"a": np.stack(a[:3])})
    assert min(matcher.best(v)[1] for v in a) > 0.7
    assert max(matcher.best(v)[1] for v in b) < CFG.similarity_threshold - 0.15


def test_enrollment_on_real_video(recognizer, people):
    enrollment, meter = Enrollment(recognizer), FaceMeter()
    for i, frame in enumerate(people["a"]):
        enrollment.update(i / 12, frame, recognizer.detect(frame), meter.measure(frame, i / 12))
    meter.close()
    assert enrollment.done and enrollment.embeddings.shape == (SAMPLES, 128)


def test_enrollment_refuses_bad_pictures(recognizer, people):
    frame = people["a"][0]
    face = recognizer.detect(frame)[0]
    crop = recognizer.align(frame, face)

    def check(picture=crop, metrics=FRONT, width=640):
        return quality_problem(picture, face, width, metrics)
    assert check() is None
    assert check(width=6400) == "too_far"
    assert check((crop * 0.2).astype(np.uint8)) == "too_dark"
    assert check(np.full_like(crop, 240)) == "too_bright"
    assert check(cv2.GaussianBlur(crop, (0, 0), 6)) == "blurry"
    assert check(metrics=LEFT) == "look_straight" == check(metrics=None)
    assert check(metrics=SHUT) == "open_eyes"
    enrollment = Enrollment(recognizer)
    enrollment.update(0, frame, [face, face], FRONT)
    assert enrollment.hint == "one_person" and enrollment.count == 0


def test_enrollment_restarts_when_the_person_changes(recognizer, people):
    enrollment = Enrollment(recognizer)
    for i, frame in enumerate([people["a"][0], people["a"][6], people["b"][0]]):
        enrollment.update(float(i), frame, recognizer.detect(frame), FRONT)
    assert enrollment.count == 1


def test_face_is_not_lost_while_the_head_turns(recognizer):
    frames = video_frames("person_a.mp4", 5, 13)
    assert [len(recognizer.detect(f)) for f in frames] == [1] * len(frames)


def test_no_face_in_noise(recognizer):
    noise = np.random.default_rng(0).integers(0, 255, (480, 640, 3), np.uint8)
    assert recognizer.detect(noise) == []


def test_c6_tilting_a_flat_photo_is_not_a_head_turn(people):
    """Rotate a still picture in 3D: the nose/cheek ratio must stay below a real turn."""
    photo = cv2.resize(people["a"][0], None, fx=1.2, fy=1.2)
    h, w = photo.shape[:2]
    corners = np.float32([[-w / 2, -h / 2], [w / 2, -h / 2], [w / 2, h / 2], [-w / 2, h / 2]])
    meter, measured = FaceMeter(), []
    for i, angle in enumerate(np.linspace(-50, 50, 41)):
        a, depth = np.deg2rad(angle), 900.0
        target = np.float32([[depth * x * np.cos(a) / (depth + x * np.sin(a)) + w / 2,
                              depth * y / (depth + x * np.sin(a)) + h / 2] for x, y in corners])
        matrix = cv2.getPerspectiveTransform(corners + np.float32([w / 2, h / 2]), target)
        metrics = meter.measure(cv2.warpPerspective(photo, matrix, (w, h)), i / 20)
        if metrics:
            measured.append(metrics)
    meter.close()
    assert len(measured) > 25
    assert max(abs(m.yaw) for m in measured) < 0.5  # a turn needs 0.55
    assert max(m.eye_closed for m in measured) < 0.3


def test_yaw_ratio_geometry():
    points = np.zeros((478, 2))
    points[33], points[263], points[234], points[454] = (-1, 0), (1, 0), (-2, 1), (2, 1)
    points[1] = (0, 1)
    assert yaw_ratio(points) == pytest.approx(0)
    points[1] = (1, 1)
    assert yaw_ratio(points) == pytest.approx(0.5)


def test_face_geometry_helpers():
    row = np.array([10, 20, 40, 60, 20, 30, 40, 30, 30, 45, 0, 0, 0, 0, 0.9], np.float32)
    face = Face(row)
    assert face.box == (10, 20, 40, 60) and face.center == (30, 50) and face.frontal
    row[8] = 45
    assert not Face(row).frontal
