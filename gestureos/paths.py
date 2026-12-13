"""Locations of bundled resources and of per-user data."""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
MODELS_DIR = PACKAGE_DIR / "models"
DEFAULT_CONFIG = PACKAGE_DIR / "default_config.toml"

HAND_MODEL = "hand_landmarker.task"
FACE_MESH_MODEL = "face_landmarker.task"
FACE_DETECTOR_MODEL = "face_detection_yunet_2023mar.onnx"
FACE_EMBEDDER_MODEL = "face_recognition_sface_2021dec.onnx"

MODEL_SHA256 = {
    HAND_MODEL: "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1",
    FACE_MESH_MODEL: "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff",
    FACE_DETECTOR_MODEL: "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    FACE_EMBEDDER_MODEL: "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
}


class ModelError(RuntimeError):
    """A bundled model file is missing or does not match its checksum."""


def load_model(name: str) -> bytes:
    """Read a bundled model and verify its integrity.

    Models are handed to the libraries as bytes because their C++ file APIs fail on
    some non-ASCII Windows paths (e.g. ``C:\\Users\\Hélène``).
    """
    path = MODELS_DIR / name
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ModelError(f"Model file missing: {path}") from exc
    if hashlib.sha256(data).hexdigest() != MODEL_SHA256[name]:
        raise ModelError(f"Model file corrupted: {path}")
    return data


def user_data_dir() -> Path:
    """Per-user data folder (``GESTUREOS_HOME`` overrides it)."""
    override = os.environ.get("GESTUREOS_HOME")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "GestureOS"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "GestureOS"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "gestureos"
