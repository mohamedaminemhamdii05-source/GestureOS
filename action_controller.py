import platform
import subprocess

# ── Windows volume control via pycaw ──────────────────────────────────── #
WINDOWS_AUDIO = False
try:
    from ctypes import cast, POINTER
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    _devices   = AudioUtilities.GetSpeakers()
    _interface = _devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    _volume_ctrl = cast(_interface, POINTER(IAudioEndpointVolume))
    WINDOWS_AUDIO = True
    print("✅ Windows audio controller ready")
except Exception as e:
    print(f"⚠  Audio controller not available: {e}")

# ── Screen brightness ─────────────────────────────────────────────────── #
BRIGHTNESS_AVAILABLE = False
try:
    import screen_brightness_control as sbc
    BRIGHTNESS_AVAILABLE = True
    print("✅ Brightness controller ready")
except Exception as e:
    print(f"⚠  Brightness controller not available: {e}")

# ── PyAutoGUI for media keys ──────────────────────────────────────────── #
try:
    import pyautogui
    pyautogui.FAILSAFE = False
    PYAUTOGUI_AVAILABLE = True
    print("✅ Media key controller ready")
except Exception:
    PYAUTOGUI_AVAILABLE = False


class ActionController:
    def __init__(self):
        self._muted       = False
        self._last_vol    = 50
        self._last_bright = 50

    # ── Volume ──────────────────────────────────────────────────────── #
    def set_volume(self, level):
        level = max(0, min(100, int(level)))
        self._last_vol = level
        try:
            if WINDOWS_AUDIO:
                _volume_ctrl.SetMasterVolumeLevelScalar(level / 100.0, None)
            print(f"🔊 Volume → {level}%")
        except Exception as e:
            print(f"Volume error: {e}")

    def get_volume(self):
        return self._last_vol

    # ── Mute toggle ─────────────────────────────────────────────────── #
    def toggle_mute(self):
        try:
            self._muted = not self._muted
            if WINDOWS_AUDIO:
                _volume_ctrl.SetMute(self._muted, None)
            state = "MUTED 🔇" if self._muted else "UNMUTED 🔊"
            print(f"Mic → {state}")
        except Exception as e:
            print(f"Mute error: {e}")

    # ── Brightness ──────────────────────────────────────────────────── #
    def set_brightness(self, level):
        level = max(10, min(100, int(level)))
        self._last_bright = level
        try:
            if BRIGHTNESS_AVAILABLE:
                sbc.set_brightness(level)
            print(f"💡 Brightness → {level}%")
        except Exception as e:
            print(f"Brightness error: {e}")

    def get_brightness(self):
        return self._last_bright

    # ── Media controls ──────────────────────────────────────────────── #
    def media_control(self, cmd):
        key_map = {
            "play_pause": "playpause",
            "next_track": "nexttrack",
            "prev_track": "prevtrack"
        }
        if PYAUTOGUI_AVAILABLE and cmd in key_map:
            pyautogui.press(key_map[cmd])
            print(f"🎵 Media → {cmd}")

    # ── Slide controls ──────────────────────────────────────────────── #
    def next_slide(self):
        if PYAUTOGUI_AVAILABLE:
            pyautogui.press("right")
            print("▶️  Next slide")

    def prev_slide(self):
        if PYAUTOGUI_AVAILABLE:
            pyautogui.press("left")
            print("◀️  Previous slide")

    # ── Lock screen ─────────────────────────────────────────────────── #
    def lock_screen(self):
        try:
            if platform.system() == "Windows":
                import ctypes
                ctypes.windll.user32.LockWorkStation()
            print("🔒 Screen locked")
        except Exception as e:
            print(f"Lock error: {e}")
