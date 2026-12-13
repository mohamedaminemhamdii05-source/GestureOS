"""Typed configuration loaded from TOML, with validation."""

from __future__ import annotations

import shutil
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

from .paths import DEFAULT_CONFIG

POSES = ("index_up", "two_fingers", "three_fingers", "open_palm", "fist", "call_me")
SWIPES = ("swipe_left", "swipe_right")
ONE_SHOT_ACTIONS = (
    "play_pause", "mute", "next_track", "previous_track", "next_slide", "previous_slide",
)
HELD_ACTIONS = ("volume", "brightness_up", "brightness_down", "lock_screen")


class ConfigError(ValueError):
    """The configuration file is invalid; the message is meant for the user."""


@dataclass(frozen=True)
class CameraConfig:
    index: int = 0
    width: int = 640
    height: int = 480
    max_fps: int = 30


@dataclass(frozen=True)
class AuthConfig:
    similarity_threshold: float = 0.45
    liveness_steps: int = 2
    attempt_timeout: float = 20.0
    max_failures: int = 3
    lockout_base: float = 30.0
    lockout_max: float = 3600.0
    idle_timeout: float = 300.0
    away_timeout: float = 10.0
    session_max: float = 14400.0


@dataclass(frozen=True)
class GestureConfig:
    hand: str = "any"
    stable_time: float = 0.12
    hold_time: float = 0.5
    activation_hold: float = 0.8
    lock_hold: float = 3.0
    cooldown: float = 1.0
    pause_after: float = 15.0


@dataclass(frozen=True)
class VolumeConfig:
    sensitivity: float = 1.0
    smoothing: float = 0.15
    dead_zone: float = 1.0


@dataclass(frozen=True)
class BrightnessConfig:
    step: int = 10
    repeat_delay: float = 0.8
    minimum: int = 10


def _default_mapping() -> dict[str, str]:
    return {
        "index_up": "volume", "two_fingers": "brightness_up", "three_fingers": "brightness_down",
        "open_palm": "play_pause", "fist": "mute", "call_me": "lock_screen",
        "swipe_right": "next_track", "swipe_left": "previous_track",
    }


@dataclass(frozen=True)
class Config:
    language: str = "auto"
    camera: CameraConfig = field(default_factory=CameraConfig)
    auth: AuthConfig = field(default_factory=AuthConfig)
    gestures: GestureConfig = field(default_factory=GestureConfig)
    volume: VolumeConfig = field(default_factory=VolumeConfig)
    brightness: BrightnessConfig = field(default_factory=BrightnessConfig)
    mapping: dict[str, str] = field(default_factory=_default_mapping)


_SECTIONS = {
    "camera": CameraConfig, "auth": AuthConfig, "gestures": GestureConfig,
    "volume": VolumeConfig, "brightness": BrightnessConfig,
}

# Inclusive bounds. They also stop a typo from silently disabling a protection.
_LIMITS: dict[str, tuple[float, float]] = {
    "camera.index": (0, 20), "camera.width": (320, 3840), "camera.height": (240, 2160),
    "camera.max_fps": (5, 120),
    "auth.similarity_threshold": (0.363, 0.9), "auth.liveness_steps": (2, 4),
    "auth.attempt_timeout": (8, 120), "auth.max_failures": (1, 10),
    "auth.lockout_base": (5, 3600), "auth.lockout_max": (30, 86400),
    "auth.idle_timeout": (10, 86400), "auth.away_timeout": (3, 3600),
    "auth.session_max": (60, 86400),
    "gestures.stable_time": (0, 1), "gestures.hold_time": (0.1, 5),
    "gestures.activation_hold": (0.3, 5), "gestures.lock_hold": (1, 10),
    "gestures.cooldown": (0.2, 10), "gestures.pause_after": (2, 3600),
    "volume.sensitivity": (0.1, 5), "volume.smoothing": (0, 2), "volume.dead_zone": (0, 10),
    "brightness.step": (1, 50), "brightness.repeat_delay": (0.2, 5),
    "brightness.minimum": (0, 50),
}


def _section(name: str, cls: Any, raw: Any) -> Any:
    if not isinstance(raw, dict):
        raise ConfigError(f"[{name}] must be a section")
    known = {f.name: f for f in fields(cls)}
    values: dict[str, Any] = {}
    key: str
    value: Any
    for key, value in raw.items():
        full = f"{name}.{key}"
        if key not in known:
            raise ConfigError(f"unknown setting: {full}")
        expected: Any = type(known[key].default)
        if expected is float and type(value) is int:
            value = float(value)
        if type(value) is not expected:
            raise ConfigError(f"{full} must be of type {expected.__name__}")
        if full in _LIMITS:
            low, high = _LIMITS[full]
            if not low <= value <= high:
                raise ConfigError(f"{full} must be between {low} and {high}")
        values[key] = value
    return cls(**values)


def _mapping(raw: Any) -> dict[str, str]:
    if not isinstance(raw, dict):
        raise ConfigError("[mapping] must be a section")
    result = _default_mapping()
    for gesture, action in raw.items():
        if gesture not in POSES + SWIPES:
            raise ConfigError(f"unknown gesture in [mapping]: {gesture}")
        allowed: tuple[str, ...] = (*ONE_SHOT_ACTIONS, "none")
        if gesture in POSES:
            allowed += HELD_ACTIONS
        if action not in allowed:
            raise ConfigError(f"mapping.{gesture}: '{action}' is not allowed; "
                              f"choose one of {', '.join(allowed)}")
        result[gesture] = action
    return result


def parse_config(raw: dict[str, Any]) -> Config:
    """Validate a parsed TOML document."""
    values: dict[str, Any] = {}
    for key, value in raw.items():
        if key == "language":
            if value not in ("auto", "fr", "en"):
                raise ConfigError('language must be "auto", "fr" or "en"')
            values[key] = value
        elif key == "mapping":
            values[key] = _mapping(value)
        elif key in _SECTIONS:
            values[key] = _section(key, _SECTIONS[key], value)
        else:
            raise ConfigError(f"unknown setting: {key}")
    config = Config(**values)
    if config.gestures.hand not in ("any", "left", "right"):
        raise ConfigError('gestures.hand must be "any", "left" or "right"')
    return config


def load_config(path: Path) -> Config:
    """Load ``path``, creating it from the commented defaults on first use."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DEFAULT_CONFIG, path)
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8-sig"))  # Notepad may add a BOM
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"cannot read {path}: {exc}") from exc
    return parse_config(raw)
