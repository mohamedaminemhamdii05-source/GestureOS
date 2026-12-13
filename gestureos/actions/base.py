"""Interfaces between the application and the operating system."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class BackendError(RuntimeError):
    """The operating system refused or does not support an operation."""


class AudioBackend(Protocol):
    def get_volume(self) -> int: ...
    def set_volume(self, level: int) -> None: ...
    def get_mute(self) -> bool: ...
    def set_mute(self, muted: bool) -> None: ...


class BrightnessBackend(Protocol):
    def get(self) -> int: ...
    def set(self, level: int) -> None: ...


class SystemBackend(Protocol):
    def press(self, key: str) -> None:
        """Press a key named in ``dispatcher.KEYS``."""

    def lock(self) -> None: ...
    def is_locked(self) -> bool: ...


@dataclass(frozen=True)
class Backends:
    audio: AudioBackend
    brightness: BrightnessBackend
    system: SystemBackend
    simulated: bool = False


def create_backends() -> Backends:
    """Backends for the current operating system. Never raises."""
    import sys

    if sys.platform == "win32":
        from .windows import WindowsAudio, WindowsBrightness, WindowsSystem

        return Backends(WindowsAudio(), WindowsBrightness(), WindowsSystem())
    from .fallback import UnsupportedAudio, UnsupportedBrightness, UnsupportedSystem

    return Backends(UnsupportedAudio(), UnsupportedBrightness(), UnsupportedSystem())
