"""Configuration, texts, camera, drawing, command line and diagnostics."""

from __future__ import annotations

import ast
import logging
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from conftest import ASSETS, image

import gestureos
from gestureos import __main__ as cli
from gestureos import camera, diagnostics, i18n, paths
from gestureos.actions.fallback import simulated_backends
from gestureos.config import Config, ConfigError, load_config, parse_config
from gestureos.ui import canvas
from gestureos.ui.window import CvWindow

PACKAGE = Path(gestureos.__file__).parent


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("GESTUREOS_HOME", str(tmp_path / "Hélène"))
    yield tmp_path / "Hélène"
    for handler in list(logging.getLogger().handlers):
        if isinstance(handler, logging.FileHandler):
            logging.getLogger().removeHandler(handler)
            handler.close()


# -- configuration -----------------------------------------------------------------------

def test_shipped_configuration_equals_the_built_in_defaults(tmp_path):
    path = tmp_path / "new" / "config.toml"
    assert load_config(path) == Config()
    assert path.exists()


@pytest.mark.parametrize(("raw", "message"), [
    ({"colour": 1}, "unknown setting"),
    ({"camera": {"idx": 1}}, "camera.idx"),
    ({"camera": 3}, "section"),
    ({"mapping": []}, "section"),
    ({"camera": {"index": "0"}}, "type int"),
    ({"camera": {"index": True}}, "type int"),
    ({"auth": {"similarity_threshold": 0.0}}, "between"),
    ({"auth": {"liveness_steps": 0}}, "between"),
    ({"language": "de"}, "language"),
    ({"gestures": {"hand": "both"}}, "hand"),
    ({"mapping": {"nose": "mute"}}, "nose"),
    ({"mapping": {"fist": "explode"}}, "explode"),
    ({"mapping": {"swipe_left": "volume"}}, "swipe_left"),
])
def test_invalid_configuration_is_explained(raw, message):
    with pytest.raises(ConfigError, match=message):
        parse_config(raw)


def test_configuration_file_variants(tmp_path):
    path = tmp_path / "config.toml"
    path.write_bytes(b"\xef\xbb\xbf[auth]\nidle_timeout = 60\n")  # BOM, int for a float
    assert load_config(path).auth.idle_timeout == 60.0
    path.write_text("[auth")
    with pytest.raises(ConfigError, match="cannot read"):
        load_config(path)


# -- texts ---------------------------------------------------------------------------------

def test_every_text_exists_in_both_languages_with_the_same_fields():
    for key, (english, french) in i18n.all_keys().items():
        assert english and french, key
        assert set(re.findall(r"{\w+}", english)) == set(re.findall(r"{\w+}", french)), key


def test_every_gesture_action_and_lock_reason_has_a_text():
    keys = i18n.all_keys()
    config = Config()
    for gesture, action in config.mapping.items():
        assert f"pose_{gesture}" in keys and f"act_{action}" in keys
    for key in ("act_next_slide", "act_previous_slide", "lock_idle", "lock_away",
                "lock_session_max", "lock_other_person", "lock_screen_locked",
                "unknown_face", "timeout"):
        assert key in keys


def test_translator():
    tr = i18n.Translator("fr")
    assert tr("welcome_user", name="Zoé") == "Bonjour Zoé"
    tr.toggle()
    assert tr("welcome_user", name="Zoé") == "Hello Zoé"
    assert i18n.Translator("auto").language in ("fr", "en")


# -- camera --------------------------------------------------------------------------------

class FakeCapture:
    """Delivers some frames, then fails like an unplugged camera."""

    def __init__(self, good):
        self.good = good

    def read(self):
        self.good -= 1
        time.sleep(0.002)
        return self.good >= 0, np.zeros((4, 4, 3), np.uint8)

    def release(self):
        pass


def test_h16_camera_reconnects_after_unplugging(monkeypatch):
    captures = [FakeCapture(5), None, FakeCapture(10**6)]
    monkeypatch.setattr(camera, "open_capture", lambda *_: captures.pop(0) if captures else None)
    monkeypatch.setattr(camera, "_RETRY_SECONDS", 0.05)
    cam = camera.Camera(0, 640, 480)
    seen = set()
    deadline = time.monotonic() + 10
    while (captures or cam.status != camera.RUNNING) and time.monotonic() < deadline:
        seen.add(cam.status)
        cam.read(0.01)
    assert camera.LOST in seen and cam.status == camera.RUNNING
    frame = cam.read(1)
    assert frame is not None and cam.now() - frame.t < 1
    cam.close()
    assert not cam._thread.is_alive()


def test_camera_not_found(monkeypatch):
    closed = SimpleNamespace(isOpened=lambda: False, release=lambda: None)
    monkeypatch.setattr(cv2, "VideoCapture", lambda *_: closed)
    assert camera.open_capture(7, 640, 480) is None


def test_video_file():
    source = camera.VideoFile(ASSETS / "person_b.mp4")
    first, second = source.read(0), source.read(0)
    assert second.t - first.t == pytest.approx(1 / 12, abs=0.01)
    while source.read(0):
        pass
    assert source.status == camera.FINISHED
    source.close()
    with pytest.raises(camera.CameraError):
        camera.VideoFile(Path("missing.mp4"))


# -- drawing ---------------------------------------------------------------------------------

def test_text_is_clipped_and_accents_are_drawn():
    picture = np.zeros((50, 100, 3), np.uint8)
    for x, y in ((-500, 0), (90, 40), (-10, -10), (10, 200)):
        canvas.put_text(picture, "Éàç très long", x, y)
    canvas.put_text(picture, "", 0, 0)
    assert picture.any()
    assert not np.array_equal(canvas._text_mask("é", 30), canvas._text_mask("e", 30))
    assert canvas.wrap("aa bb cc", 20, 1) == ["aa", "bb", "cc"]


def test_closing_the_window_with_the_x_button(monkeypatch):
    visible = [1.0]
    monkeypatch.setattr(cv2, "namedWindow", lambda *_: None)
    monkeypatch.setattr(cv2, "imshow", lambda *_: None)
    monkeypatch.setattr(cv2, "waitKey", lambda *_: ord("h"))
    monkeypatch.setattr(cv2, "getWindowProperty", lambda *_: visible[0])
    window = CvWindow()
    assert window.show(np.zeros((2, 2, 3), np.uint8)) == ord("h") and not window.closed
    visible[0] = 0.0
    assert window.show(np.zeros((2, 2, 3), np.uint8)) is None and window.closed


# -- models and privacy ------------------------------------------------------------------------

def test_corrupted_or_missing_model_is_detected(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "MODELS_DIR", tmp_path)
    with pytest.raises(paths.ModelError, match="missing"):
        paths.load_model(paths.HAND_MODEL)
    (tmp_path / paths.HAND_MODEL).write_bytes(b"x")
    with pytest.raises(paths.ModelError, match="corrupted"):
        paths.load_model(paths.HAND_MODEL)


def test_h14_no_network_code():
    banned = {"socket", "urllib", "http", "requests", "ssl", "ftplib", "pickle"}
    for path in PACKAGE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            assert not banned & {n.split(".")[0] for n in names}, path


def test_h14_mediapipe_has_no_usage_log_uploader():
    import mediapipe

    for path in Path(mediapipe.__file__).parent.rglob("*"):
        if path.suffix in (".dll", ".pyd", ".so"):
            assert b"ClearcutUploader" not in path.read_bytes(), path


def test_c5_no_personal_data_in_the_repository():
    root = PACKAGE.parent
    for pattern in ("*.db", "*.pkl", "*.key", "access_log*"):
        # Tool caches (.mypy_cache, .git...) and build outputs are not part of the deliverable.
        found = [p for p in root.rglob(pattern)
                 if not any(part.startswith(".") or part in {"venv", "build", "dist"}
                            for part in p.relative_to(root).parent.parts)]
        assert not found


# -- command line --------------------------------------------------------------------------------

@pytest.fixture
def gesture_video(tmp_path):
    path = tmp_path / "show.mp4"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 12, (480, 360))
    for name, frames in (("ok_sign.jpg", 20), (None, 6), ("fist.jpg", 20)):
        picture = (np.full((360, 480, 3), 120, np.uint8) if name is None
                   else cv2.resize(image(name), (480, 360)))
        for _ in range(frames):
            writer.write(picture)
    writer.release()
    return path


def test_video_mode(home, gesture_video, capsys):
    assert cli.main(["--headless", "--video", str(gesture_video)]) == 0
    out = capsys.readouterr().out
    assert "46 frames" in out and "enabled x1, mute x1" in out
    assert not (home / "gestureos.db").exists()  # the demo stores nothing
    assert cli.main(["--headless", "--video", str(gesture_video), "--max-seconds", "1"]) == 0
    assert "Commands: " in capsys.readouterr().out


def test_bad_arguments(home):
    assert cli.main(["--video", "missing.mp4", "--headless"]) == 1
    with pytest.raises(SystemExit):
        cli.main(["--headless"])
    home.mkdir(exist_ok=True)
    (home / "config.toml").write_text("language = 3")
    assert cli.main(["--video", "x.mp4", "--headless"]) == 1


def test_delete_data(home, monkeypatch):
    from gestureos.storage.db import Storage

    Storage(home).close()
    monkeypatch.setattr(sys, "stdin", None)
    assert cli.main(["--delete-data"]) == 2
    assert (home / "gestureos.db").exists()
    assert cli.main(["--delete-data", "--yes"]) == 0
    assert not (home / "gestureos.db").exists() and not (home / "template.key").exists()


def test_h2_output_on_a_legacy_console(monkeypatch, tmp_path):
    with open(tmp_path / "out", "w", encoding="cp1252") as stream:
        monkeypatch.setattr(sys, "stdout", stream)
        cli._say("é → 🖐")
    assert (tmp_path / "out").read_bytes().startswith("é".encode("cp1252"))
    monkeypatch.setattr(sys, "stdout", None)  # windowed executable
    cli._say("x")


def test_live_mode_starts_and_stops_cleanly(home, monkeypatch):
    from gestureos.actions import base
    from gestureos.ui import window

    class Quick(window.HeadlessWindow):
        def show(self, picture):
            super().show(picture)
            return window.ESC if self.frames > 2 else None

    monkeypatch.setattr(base, "create_backends", simulated_backends)
    monkeypatch.setattr(window, "CvWindow", Quick)
    monkeypatch.setattr(camera, "open_capture", lambda *_: None)
    assert cli.main(["--camera", "3"]) == 0
    (home / "template.key").write_bytes(b"garbage")
    assert cli.main([]) == 1  # unreadable key: explained, no traceback


def test_unexpected_error_is_logged_with_its_traceback(home, monkeypatch):
    monkeypatch.setattr(cli, "_run_live", lambda *_: 1 / 0)
    assert cli.main([]) == 1
    assert "ZeroDivisionError" in (home / "logs" / "gestureos.log").read_text(encoding="utf-8")
    monkeypatch.setattr(cli, "_run_live", lambda *_: (_ for _ in ()).throw(KeyboardInterrupt))
    assert cli.main([]) == 0


def test_check_reports_every_component(home, monkeypatch, capsys):
    monkeypatch.setattr(diagnostics, "create_backends", simulated_backends)
    monkeypatch.setattr(diagnostics, "open_capture", lambda *_: None)
    assert cli.main(["--check"]) == 1  # no camera
    out = capsys.readouterr().out
    assert "[FAIL] Camera" in out and out.count("[ OK ]") >= 7

    picture = np.zeros((480, 640, 3), np.uint8)
    capture = SimpleNamespace(read=lambda: (True, picture), release=lambda: None)
    monkeypatch.setattr(diagnostics, "open_capture", lambda *_: capture)
    assert cli.main(["--check"]) == 0
    assert "black" in capsys.readouterr().out
