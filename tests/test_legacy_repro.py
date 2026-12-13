"""Phase 2 - reproduction of the critical/high defects in the code AS RECEIVED.

Every test here asserts the *buggy* behaviour, so a green run proves the defect exists.
Run in an environment with mediapipe<=0.10.21 (the last one with ``mp.solutions``):
    python -X utf8 -m pytest tests/test_legacy_repro.py -s
"""
import pickle
import sqlite3
import sys
import types
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
pytest.importorskip("mediapipe.python.solutions")
import action_controller  # noqa: E402
import face_auth  # noqa: E402
import gesture_engine  # noqa: E402
import main as legacy_main  # noqa: E402


@pytest.fixture
def in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


class Det:
    """Minimal stand-in for a MediaPipe detection covering the whole frame."""
    class location_data:  # noqa: N801
        class relative_bounding_box:  # noqa: N801
            xmin = ymin = 0.0
            width = height = 1.0


def feats(auth, img):
    return auth._extract_face_features(img, Det)


def cosine(a, b):
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-6))


def test_c1_unrelated_images_match_as_same_face(in_tmp):
    """Not even faces: random noise 'authenticates' against a smooth gradient."""
    auth = face_auth.FaceAuthSystem()
    rng = np.random.default_rng(0)
    noise = rng.integers(0, 256, (200, 200, 3), np.uint8)
    ramp = np.repeat(np.tile(np.linspace(0, 255, 200, dtype=np.uint8), (200, 1))[..., None], 3, 2)
    score = cosine(feats(auth, noise), feats(auth, ramp))
    print("noise vs gradient similarity:", round(score, 3))
    assert score > 0.7


class FakeCap:
    def __init__(self, *_):
        self.n = 0

    def isOpened(self):  # noqa: N802
        return True

    def read(self):
        self.n += 1
        return self.n < 60, np.zeros((480, 640, 3), np.uint8)

    def release(self):
        pass


class ScriptedEngine:
    gesture = "none"

    def detect(self, frame):
        return frame

    def classify(self):
        return self.gesture

    def get_index_y(self):
        return 100


def run_main(monkeypatch, gesture="none", answers=(), auth_user="alice", register=False):
    """Run legacy main() headless and return (stdout-visible calls, engine started?)."""
    calls = []
    state = {"engine": False}

    class Engine(ScriptedEngine):
        def __init__(self):
            state["engine"] = True
            self.gesture = gesture

    class Ctl:
        def __getattr__(self, name):
            return lambda *a: calls.append((name, *a))

    class Auth:
        conn = types.SimpleNamespace(
            execute=lambda *_: types.SimpleNamespace(fetchone=lambda: (1,)))

        def authenticate(self, timeout):
            return auth_user

        def register_face(self, name):
            calls.append(("register_face", name))
            return register

    it = iter(answers)
    monkeypatch.setattr("builtins.input", lambda *_: next(it))
    monkeypatch.setattr(legacy_main, "FaceAuthSystem", Auth)
    monkeypatch.setattr(legacy_main, "GestureEngine", Engine)
    monkeypatch.setattr(legacy_main, "ActionController", Ctl)
    monkeypatch.setattr(cv2, "VideoCapture", FakeCap)
    monkeypatch.setattr(cv2, "imshow", lambda *_: None)
    monkeypatch.setattr(cv2, "waitKey", lambda *_: -1)
    monkeypatch.setattr(cv2, "destroyAllWindows", lambda: None)
    legacy_main.main()
    return calls, state["engine"]


def test_c2_rejected_stranger_gets_in_even_if_registration_fails(monkeypatch):
    """Face refused -> answer 'y' -> type any name -> press ESC in registration -> logged in."""
    calls, engine_started = run_main(
        monkeypatch, answers=["y", "intruder"], auth_user=None, register=False)
    assert ("register_face", "intruder") in calls
    assert engine_started  # control loop runs for an unauthenticated, unregistered person


def test_c3_database_blob_executes_code(in_tmp):
    """A tampered users row runs arbitrary code at startup (harmless payload here)."""
    class Evil:
        def __reduce__(self):
            return (Path.write_text, (Path("pwned.txt"), "x"))

    face_auth.FaceAuthSystem().conn.close()
    conn = sqlite3.connect("data/gestureos.db")
    conn.execute("INSERT INTO users(name, face_encoding) VALUES('x', ?)", (pickle.dumps(Evil()),))
    conn.commit()
    face_auth.FaceAuthSystem()
    assert Path("pwned.txt").exists()


def test_h_template_stored_in_clear(in_tmp):
    auth = face_auth.FaceAuthSystem()
    vec = np.arange(33, dtype=np.float64)
    auth.conn.execute("INSERT INTO users(name, face_encoding) VALUES('bob', ?)", (pickle.dumps(vec),))
    auth.conn.commit()
    raw = Path("data/gestureos.db").read_bytes()
    assert vec.tobytes()[:64] in raw


def test_h_lock_screen_unreachable(monkeypatch):
    # Even if the classifier did return five_fingers, 59 held frames never lock the screen.
    calls, _ = run_main(monkeypatch, gesture="five_fingers")
    assert not [c for c in calls if c[0] == "lock_screen"]


def test_h_classifier_never_returns_five_fingers():
    eng = gesture_engine.GestureEngine.__new__(gesture_engine.GestureEngine)
    seen = set()
    for mask in range(32):
        bits = [(mask >> i) & 1 for i in range(5)]
        eng.landmarks = [(0, 0)] * 21
        eng._fingers_up = lambda b=bits: b
        seen.add(eng.classify())
    print("reachable gestures:", sorted(seen))
    assert "five_fingers" not in seen and not {s for s in seen if "swipe" in s}


def test_h_volume_fires_once_while_finger_keeps_moving(monkeypatch):
    ys = iter(range(150, 400, 4))
    monkeypatch.setattr(ScriptedEngine, "get_index_y", lambda self: next(ys))
    calls, _ = run_main(monkeypatch, gesture="index_up")
    assert len([c for c in calls if c[0] == "set_volume"]) == 1


def test_h_open_palm_toggles_media_just_by_showing_hand(monkeypatch):
    calls, _ = run_main(monkeypatch, gesture="open_palm")
    assert ("media_control", "play_pause") in calls


def test_h_success_reported_without_backend(monkeypatch, capsys):
    monkeypatch.setattr(action_controller, "WINDOWS_AUDIO", False)
    monkeypatch.setattr(action_controller, "BRIGHTNESS_AVAILABLE", False)
    c = action_controller.ActionController()
    c.set_volume(73)
    c.toggle_mute()
    c.set_brightness(0)
    out = capsys.readouterr().out
    assert "73%" in out and "Mic" in out and "10%" in out  # UI shows 0, controller applies 10


def test_h_current_pycaw_breaks_volume():
    """With the pycaw release pip installs today, audio control is dead from import time."""
    from pycaw.pycaw import AudioUtilities
    assert not hasattr(AudioUtilities.GetSpeakers(), "Activate")
    assert action_controller.WINDOWS_AUDIO is False


def _hand(rotation_deg=0.0, mirror=False):
    """Synthetic upright fist-with-index-up hand in pixels."""
    pts = np.zeros((21, 2))
    pts[0] = (0, 0)
    pts[1:5] = [(-30, -20), (-45, -45), (-25, -60), (-5, -62)]          # folded thumb
    pts[5:9] = [(-25, -95), (-27, -135), (-28, -160), (-29, -185)]      # index up
    for f, x in ((9, 0), (13, 20), (17, 40)):                           # folded
        pts[f:f + 4] = [(x, -95), (x, -118), (x, -95), (x, -75)]
    if mirror:
        pts[:, 0] *= -1
    a = np.deg2rad(rotation_deg)
    pts = pts @ np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]])
    return [(int(x) + 320, int(y) + 300) for x, y in pts]


def test_h_classification_depends_on_hand_side_and_rotation():
    eng = gesture_engine.GestureEngine.__new__(gesture_engine.GestureEngine)
    res = {}
    for key, kw in {"upright": {}, "mirrored": {"mirror": True}, "rot90": {"rotation_deg": 90},
                    "rot-90": {"rotation_deg": -90}}.items():
        eng.landmarks = _hand(**kw)
        res[key] = eng.classify()
    print(res)
    assert len(set(res.values())) > 1  # same pose, different answers
