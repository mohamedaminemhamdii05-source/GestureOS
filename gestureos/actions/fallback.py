"""Backends for unsupported systems (honest errors) and for the demo mode (in memory)."""

from __future__ import annotations

import sys
from typing import NoReturn

from .base import BackendError, Backends


def _unsupported() -> NoReturn:
    raise BackendError(f"not supported on this system ({sys.platform})")


class UnsupportedAudio:
    def get_volume(self) -> int:
        _unsupported()

    def set_volume(self, level: int) -> None:
        _unsupported()

    def get_mute(self) -> bool:
        _unsupported()

    def set_mute(self, muted: bool) -> None:
        _unsupported()


class UnsupportedBrightness:
    def get(self) -> int:
        _unsupported()

    def set(self, level: int) -> None:
        _unsupported()


class UnsupportedSystem:
    def press(self, key: str) -> None:
        _unsupported()

    def lock(self) -> None:
        _unsupported()

    def is_locked(self) -> bool:
        return False


class SimulatedAudio:
    def __init__(self, volume: int = 50) -> None:
        self.volume = volume
        self.muted = False

    def get_volume(self) -> int:
        return self.volume

    def set_volume(self, level: int) -> None:
        self.volume = level

    def get_mute(self) -> bool:
        return self.muted

    def set_mute(self, muted: bool) -> None:
        self.muted = muted


class SimulatedBrightness:
    def __init__(self, level: int = 50) -> None:
        self.level = level

    def get(self) -> int:
        return self.level

    def set(self, level: int) -> None:
        self.level = level


class SimulatedSystem:
    def __init__(self) -> None:
        self.keys: list[str] = []
        self.locks = 0

    def press(self, key: str) -> None:
        self.keys.append(key)

    def lock(self) -> None:
        self.locks += 1

    def is_locked(self) -> bool:
        return False


def simulated_backends() -> Backends:
    """Used by ``--video``: nothing on the real PC is touched."""
    return Backends(SimulatedAudio(), SimulatedBrightness(), SimulatedSystem(), simulated=True)
