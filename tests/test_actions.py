from __future__ import annotations

import sys
import threading
import time
from types import SimpleNamespace

import pytest

from gestureos.actions import base
from gestureos.actions.base import BackendError, Backends
from gestureos.actions.dispatcher import ActionDispatcher
from gestureos.actions.fallback import (
    SimulatedAudio,
    SimulatedBrightness,
    SimulatedSystem,
    UnsupportedAudio,
    UnsupportedBrightness,
    UnsupportedSystem,
)


@pytest.fixture
def start():
    running = []

    def _start(audio=None, brightness=None, system=None, minimum=10):
        worker = ActionDispatcher(Backends(audio or SimulatedAudio(), brightness or
                                           SimulatedBrightness(), system or SimulatedSystem()),
                                  minimum)
        worker.start()
        running.append(worker)
        assert worker.flush()
        return worker
    yield _start
    for worker in running:
        worker.stop()


def test_reads_the_real_state_at_start(start):
    audio = SimulatedAudio(23)
    audio.muted = True
    worker = start(audio, SimulatedBrightness(71))
    assert (worker.volume, worker.muted, worker.brightness) == (23, True, 71)


def test_mute_toggles_the_system_state_not_a_private_copy(start):
    audio = SimulatedAudio()
    worker = start(audio)
    audio.muted = True  # the user muted with the keyboard
    worker.execute("mute")
    worker.flush()
    assert audio.muted is False
    assert worker.feedback()[0].value is False


def test_follows_external_changes(start):
    audio = SimulatedAudio(50)
    worker = start(audio)
    audio.volume = 10
    deadline = time.monotonic() + 5
    while worker.volume != 10 and time.monotonic() < deadline:
        time.sleep(0.05)
    assert worker.volume == 10


def test_brightness_respects_limits(start):
    screen = SimulatedBrightness(25)
    worker = start(brightness=screen)
    for _ in range(4):
        worker.execute("brightness_down", 10)
    worker.flush()
    assert screen.level == 10 == worker.brightness
    screen.level = 95
    worker.execute("brightness_up", 10)
    worker.flush()
    assert screen.level == 100


def test_media_slides_and_lock(start):
    system = SimulatedSystem()
    worker = start(system=system)
    for action in ("play_pause", "next_track", "previous_track", "next_slide", "previous_slide",
                   "lock_screen"):
        worker.execute(action)
    worker.flush()
    assert system.keys == ["play_pause", "next_track", "previous_track", "right", "left"]
    assert system.locks == 1


def test_h7_unsupported_system_never_reports_success(start):
    worker = start(UnsupportedAudio(), UnsupportedBrightness(), UnsupportedSystem())
    assert worker.volume is None and worker.brightness is None and worker.audio_error
    worker.set_volume(40)
    for action in ("mute", "brightness_up", "play_pause", "lock_screen"):
        worker.execute(action)
    worker.flush()
    results = worker.feedback()
    assert len(results) == 5
    assert not any(r.ok for r in results) and all("not supported" in r.detail for r in results)


def test_h17_slow_brightness_does_not_block_audio_or_caller(start):
    gate = threading.Event()

    class Slow(SimulatedBrightness):
        def set(self, level):
            gate.wait(5)
            super().set(level)

    audio = SimulatedAudio()
    worker = start(audio, Slow())
    begin = time.monotonic()
    worker.execute("brightness_up")
    worker.set_volume(80)
    while audio.volume != 80 and time.monotonic() - begin < 2:
        time.sleep(0.01)
    assert time.monotonic() - begin < 1
    gate.set()


def test_volume_requests_are_coalesced(start):
    gate, calls = threading.Event(), []

    class Slow(SimulatedAudio):
        def set_volume(self, level):
            calls.append(level)
            gate.wait(5)
            super().set_volume(level)

    audio = Slow()
    worker = start(audio)
    worker.set_volume(1)
    while not calls:
        time.sleep(0.005)
    for level in range(2, 60):
        worker.set_volume(level)
    gate.set()
    worker.flush()
    assert calls == [1, 59] and audio.volume == 59


def test_worker_survives_unexpected_driver_bug(start):
    class Buggy(SimulatedAudio):
        def set_volume(self, level):
            raise ZeroDivisionError

    worker = start(Buggy())
    worker.set_volume(3)
    worker.execute("mute")
    worker.flush()
    assert [f.action for f in worker.feedback()] == ["mute"]


def test_unsupported_platform(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(BackendError):
        base.create_backends().audio.get_volume()


# -- Windows wrappers, with the libraries mocked ---------------------------------------------

class Endpoint:
    level, mute = 0.5, 0

    def GetMasterVolumeLevelScalar(self):
        return self.level

    def SetMasterVolumeLevelScalar(self, value, _):
        self.level = value

    def GetMute(self):
        return self.mute

    def SetMute(self, value, _):
        self.mute = value


def fake_pycaw(monkeypatch, device):
    module = SimpleNamespace(AudioUtilities=SimpleNamespace(GetSpeakers=lambda: device),
                             IAudioEndpointVolume=SimpleNamespace(_iid_="iid"))
    monkeypatch.setitem(sys.modules, "pycaw", SimpleNamespace(pycaw=module))
    monkeypatch.setitem(sys.modules, "pycaw.pycaw", module)
    monkeypatch.setitem(sys.modules, "comtypes", SimpleNamespace(CLSCTX_ALL=23))


@pytest.mark.parametrize("api", ["new", "old"])
def test_h1_both_pycaw_apis_work(monkeypatch, api):
    from gestureos.actions.windows import WindowsAudio

    endpoint = Endpoint()
    device = (SimpleNamespace(EndpointVolume=endpoint) if api == "new" else SimpleNamespace(
        Activate=lambda *_: SimpleNamespace(QueryInterface=lambda _: endpoint)))
    fake_pycaw(monkeypatch, device)
    audio = WindowsAudio()
    audio.set_volume(73)
    audio.set_mute(True)
    assert audio.get_volume() == 73 and audio.get_mute() is True


def test_missing_or_broken_audio_device(monkeypatch):
    from gestureos.actions.windows import WindowsAudio

    fake_pycaw(monkeypatch, None)
    with pytest.raises(BackendError, match="no audio"):
        WindowsAudio().get_volume()
    fake_pycaw(monkeypatch, SimpleNamespace(EndpointVolume=SimpleNamespace()))
    with pytest.raises(BackendError):
        WindowsAudio().set_mute(True)


def test_brightness_wrapper(monkeypatch):
    from gestureos.actions.windows import WindowsBrightness

    level = [40]
    sbc = SimpleNamespace(get_brightness=lambda: list(level),
                          set_brightness=lambda v: level.__setitem__(0, v))
    monkeypatch.setitem(sys.modules, "screen_brightness_control", sbc)
    screen = WindowsBrightness()
    screen.set(60)
    assert screen.get() == 60
    sbc.get_brightness = lambda: [None]
    with pytest.raises(BackendError, match="not supported"):
        screen.get()

    def fail(*_):
        raise RuntimeError("no monitor")
    sbc.get_brightness = sbc.set_brightness = fail
    with pytest.raises(BackendError):
        screen.get()
    with pytest.raises(BackendError):
        screen.set(5)


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 API")
def test_windows_system_calls(monkeypatch):
    import ctypes

    from gestureos.actions.windows import WindowsSystem

    calls = []
    user32 = SimpleNamespace(keybd_event=lambda *a: calls.append(a), LockWorkStation=lambda: 0)
    system = WindowsSystem()
    assert system.is_locked() is False  # the real session running the tests
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(user32=user32))
    system.press("play_pause")
    assert [c[0] for c in calls] == [0xB3, 0xB3] and calls[1][2] & 2
    with pytest.raises(BackendError, match="refused"):
        system.lock()
