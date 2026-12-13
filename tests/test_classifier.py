from __future__ import annotations

import numpy as np
import pytest
from conftest import image, make_hand

from gestureos.gestures.classifier import PoseClassifier, measure

POSES = {"": "fist", "i": "index_up", "im": "two_fingers", "imr": "three_fingers",
         "imrp": "open_palm", "timrp": "open_palm", "tp": "call_me"}


def classify(points):
    return PoseClassifier().classify(points)


@pytest.mark.parametrize("mirror", [False, True], ids=["right", "left"])
@pytest.mark.parametrize("rotation", range(-180, 180, 30))
@pytest.mark.parametrize("scale", [15, 100, 400])
def test_every_pose_any_side_rotation_and_size(mirror, rotation, scale):
    for fingers, expected in POSES.items():
        hand = make_hand(fingers, rotation=rotation, scale=scale, mirror=mirror)
        assert classify(hand) == expected, fingers
    hand = make_hand("mrp", pinch=True, rotation=rotation, scale=scale, mirror=mirror)
    assert classify(hand) == "ok_sign"


@pytest.mark.parametrize("fingers", ["t", "p", "tim", "mr", "ip", "ti"])
def test_unassigned_poses_are_unknown(fingers):
    assert classify(make_hand(fingers)) == "unknown"


@pytest.mark.parametrize(("fingers", "expected"), POSES.items())
def test_tolerates_landmark_noise(fingers, expected):
    assert classify(make_hand(fingers, noise=0.02)) == expected


def test_degenerate_input_is_unknown():
    assert classify(np.zeros((21, 2))) == "unknown"
    assert classify(np.full((21, 3), np.nan)) == "unknown"
    assert classify(np.zeros((5, 2))) == "unknown"


def test_hysteresis_prevents_flicker():
    """A finger half-way between open and closed keeps its previous state."""
    half = make_hand("i")
    folded = make_hand("")
    between = half.copy()
    between[6:9] = [(267, 170), (261, 151), (256, 167)]  # index half bent
    assert 0.49 < measure(between).openness["index"] < 0.61
    was_open, was_closed = PoseClassifier(), PoseClassifier()
    was_open.classify(half)
    was_closed.classify(folded)
    assert was_open.classify(between) == "index_up"
    assert was_closed.classify(between) == "fist"


@pytest.fixture(scope="module")
def detect():
    from gestureos.gestures.hand_tracker import HandTracker

    def run(picture, side="any"):
        tracker = HandTracker(side)
        try:
            return tracker.detect(picture, 0.0)
        finally:
            tracker.close()
    return run


@pytest.mark.parametrize("rotate", [None, 0, 1, 2], ids=["0", "90", "180", "270"])
@pytest.mark.parametrize("flip", [False, True], ids=["right", "left"])
@pytest.mark.parametrize(("name", "expected"), [
    ("fist.jpg", "fist"), ("pointing_up.jpg", "index_up"), ("victory.jpg", "two_fingers"),
    ("right_hands.jpg", "open_palm"), ("ok_sign.jpg", "ok_sign"), ("call_me.jpg", "call_me"),
    ("thumb_up.jpg", "unknown")])
def test_real_photos(detect, name, expected, flip, rotate):
    import cv2
    picture = image(name)
    if flip:
        picture = cv2.flip(picture, 1)
    if rotate is not None:
        picture = cv2.rotate(picture, rotate)
    hand = detect(picture)
    assert hand is not None
    assert classify(hand.shape) == expected


def test_hand_side_is_the_users_own(detect):
    """right_hands.jpg is an unmirrored photo of right hands."""
    import cv2
    mirrored = cv2.flip(image("right_hands.jpg"), 1)  # what the application feeds
    assert detect(mirrored).side == "right"
    assert detect(mirrored, "right") is not None
    assert detect(mirrored, "left") is None
