"""``--check``: tests every component on this PC without changing any setting."""

from __future__ import annotations

import importlib.metadata
import platform
import sys
from collections.abc import Callable
from pathlib import Path

import numpy as np

from .actions.base import BackendError, Backends, create_backends
from .camera import open_capture
from .config import Config, ConfigError, load_config
from .paths import MODEL_SHA256, load_model
from .storage.crypto import CryptoError
from .storage.db import Storage

OK, WARN, FAIL = "OK", "WARN", "FAIL"
# Later releases bundle a usage-log uploader (see AUDIT.md, H14).
MEDIAPIPE_VERSION = "0.10.21"

Result = tuple[str, str]


def _system() -> Result:
    release = platform.release()
    if sys.platform == "win32" and sys.getwindowsversion().build >= 22000:
        release = "11"  # Python 3.11 reports Windows 11 as "10"
    text = f"{platform.system()} {release}, Python {platform.python_version()}"
    if sys.platform != "win32":
        return WARN, f"{text} - PC control only works on Windows 10/11"
    return OK, text


def _mediapipe() -> Result:
    version = importlib.metadata.version("mediapipe")
    if version != MEDIAPIPE_VERSION:
        return WARN, f"{version} installed, only {MEDIAPIPE_VERSION} was validated for privacy"
    return OK, version


def _models() -> Result:
    for name in MODEL_SHA256:
        load_model(name)
    return OK, f"{len(MODEL_SHA256)} files, checksums valid"


def _vision() -> Result:
    from .auth.face_recognizer import FaceRecognizer
    from .auth.liveness import FaceMeter
    from .gestures.hand_tracker import HandTracker

    blank = np.zeros((480, 640, 3), np.uint8)
    FaceRecognizer().detect(blank)
    meter, tracker = FaceMeter(), HandTracker()
    meter.measure(blank, 0.0)
    tracker.detect(blank, 0.0)
    meter.close()
    tracker.close()
    return OK, "face and hand models run"


def _camera(config: Config) -> Result:
    camera = config.camera
    capture = open_capture(camera.index, camera.width, camera.height)
    if capture is None:
        return FAIL, (f"camera {camera.index} not found, used by another application, or blocked "
                      "(Windows Settings > Privacy > Camera)")
    try:
        brightest = 0.0
        for _ in range(15):  # let the exposure settle
            ok, image = capture.read()
            if ok:
                brightest = max(brightest, float(image.mean()))
                height, width = image.shape[:2]
    finally:
        capture.release()
    if brightest < 5:
        return WARN, f"camera {camera.index} works but the picture is black (lens covered?)"
    return OK, f"camera {camera.index}, {width} x {height}"


def _audio(backends: Backends) -> Result:
    try:
        muted = ", muted" if backends.audio.get_mute() else ""
        return OK, f"volume {backends.audio.get_volume()} %{muted}"
    except BackendError as exc:
        return WARN, f"volume control unavailable: {exc}"


def _brightness(backends: Backends) -> Result:
    try:
        return OK, f"brightness {backends.brightness.get()} %"
    except BackendError as exc:
        return WARN, f"brightness control unavailable: {exc}"


def _storage(data_dir: Path) -> Result:
    if not (data_dir / "gestureos.db").exists():
        return OK, f"not set up yet ({data_dir})"
    storage = Storage(data_dir)
    try:
        return OK, f"{len(storage.load_templates())} registered user(s) in {data_dir}"
    finally:
        storage.close()


def run_checks(data_dir: Path, report: Callable[[str], None]) -> bool:
    """Print one line per component; return False if GestureOS cannot work."""
    config = Config()

    def configuration() -> Result:
        nonlocal config
        config = load_config(data_dir / "config.toml")
        return OK, str(data_dir / "config.toml")

    backends = create_backends()
    checks: list[tuple[str, Callable[[], Result]]] = [
        ("System", _system), ("MediaPipe", _mediapipe), ("Configuration", configuration),
        ("Model files", _models), ("Vision", _vision), ("Camera", lambda: _camera(config)),
        ("Audio", lambda: _audio(backends)), ("Brightness", lambda: _brightness(backends)),
        ("User data", lambda: _storage(data_dir)),
    ]
    success = True
    for name, check in checks:
        try:
            status, detail = check()
        except (ConfigError, CryptoError) as exc:
            status, detail = FAIL, str(exc)
        except Exception as exc:  # a diagnostic must go on and report whatever is broken
            status, detail = FAIL, f"{type(exc).__name__}: {exc}"
        success &= status != FAIL
        report(f"[{status:^4}] {name:<14} {detail}")
    return success
