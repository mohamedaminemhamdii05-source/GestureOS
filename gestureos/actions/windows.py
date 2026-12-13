"""Windows 10/11 backends. Libraries are imported on first use, in the calling thread."""

from __future__ import annotations

import ctypes
import logging
import sys
from typing import Any

from .base import BackendError

log = logging.getLogger(__name__)

VIRTUAL_KEYS = {
    "play_pause": 0xB3, "next_track": 0xB0, "previous_track": 0xB1,
    "right": 0x27, "left": 0x25,
}


class WindowsAudio:
    """Default playback device, looked up at each call so that it follows device changes."""

    def _endpoint(self) -> Any:
        try:
            from pycaw.pycaw import AudioUtilities

            device = AudioUtilities.GetSpeakers()
            if device is None:
                raise BackendError("no audio output device")
            if hasattr(device, "EndpointVolume"):  # pycaw >= 20251023
                return device.EndpointVolume
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import IAudioEndpointVolume

            interface = device.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            return interface.QueryInterface(IAudioEndpointVolume)
        except BackendError:
            raise
        except Exception as exc:
            raise BackendError(f"audio device unavailable: {exc}") from exc

    def _call(self, method: str, *args: Any) -> Any:
        endpoint = self._endpoint()
        try:
            return getattr(endpoint, method)(*args)
        except Exception as exc:
            raise BackendError(f"audio: {exc}") from exc

    def get_volume(self) -> int:
        return round(self._call("GetMasterVolumeLevelScalar") * 100)

    def set_volume(self, level: int) -> None:
        self._call("SetMasterVolumeLevelScalar", level / 100, None)

    def get_mute(self) -> bool:
        return bool(self._call("GetMute"))

    def set_mute(self, muted: bool) -> None:
        self._call("SetMute", int(muted), None)


class WindowsBrightness:
    """Laptop panels (WMI) and external monitors (DDC/CI)."""

    def _sbc(self) -> Any:
        try:
            import screen_brightness_control as sbc
        except Exception as exc:
            raise BackendError(f"brightness library unavailable: {exc}") from exc
        return sbc

    def get(self) -> int:
        sbc = self._sbc()
        try:
            values = [v for v in sbc.get_brightness() if v is not None]
        except Exception as exc:
            raise BackendError(f"brightness not supported by this monitor: {exc}") from exc
        if not values:
            raise BackendError("brightness not supported by this monitor")
        return int(values[0])

    def set(self, level: int) -> None:
        sbc = self._sbc()
        try:
            sbc.set_brightness(level)
        except Exception as exc:
            raise BackendError(f"brightness not supported by this monitor: {exc}") from exc


class _SessionInfo(ctypes.Structure):
    """Start of WTSINFOEXW (level 1); only ``flags`` is used."""

    _fields_ = [("level", ctypes.c_uint32), ("_pad", ctypes.c_uint32),
                ("session_id", ctypes.c_uint32), ("state", ctypes.c_int32),
                ("flags", ctypes.c_int32)]


class WindowsSystem:
    def press(self, key: str) -> None:
        if sys.platform != "win32":
            raise BackendError("Windows only")
        code = VIRTUAL_KEYS[key]
        extended, key_up = 0x1, 0x2
        ctypes.windll.user32.keybd_event(code, 0, extended, 0)
        ctypes.windll.user32.keybd_event(code, 0, extended | key_up, 0)

    def lock(self) -> None:
        if sys.platform != "win32":
            raise BackendError("Windows only")
        if not ctypes.windll.user32.LockWorkStation():
            raise BackendError("Windows refused to lock the session")

    def is_locked(self) -> bool:
        """True while the Windows session shows the lock screen."""
        if sys.platform != "win32":
            return False
        wts = ctypes.windll.wtsapi32
        data = ctypes.c_void_p()
        size = ctypes.c_uint32()
        current_session, session_info_ex, flag_locked = 0xFFFFFFFF, 25, 0
        if not wts.WTSQuerySessionInformationW(
                None, ctypes.c_uint32(current_session), session_info_ex,
                ctypes.byref(data), ctypes.byref(size)):
            return False
        try:
            if size.value < ctypes.sizeof(_SessionInfo) or not data.value:
                return False
            info = _SessionInfo.from_address(data.value)
            return bool(info.level == 1 and info.flags == flag_locked)
        finally:
            wts.WTSFreeMemory(data)
