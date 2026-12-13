from __future__ import annotations

import itertools
from dataclasses import replace

import pytest

from gestureos.config import Config
from gestureos.gestures.state_machine import GestureController, HandInput

FPS = 25


class Player:
    """Feeds poses at a fixed rate and records (time, command)."""

    def __init__(self, config: Config | None = None, fps: int = FPS, volume: int | None = 50):
        self.controller = GestureController(config or Config())
        self.t, self.dt, self.volume = 0.0, 1 / fps, volume
        self.log: list[tuple[float, object]] = []

    def play(self, pose: str | None, seconds: float, x=(0.6, 0.6), y=(0.5, 0.5)):
        start = len(self.log)
        count = round(seconds / self.dt)
        for i in range(count):
            k = i / max(count - 1, 1)
            hand = None if pose is None else HandInput(
                pose, x[0] + k * (x[1] - x[0]), y[0] + k * (y[1] - y[0]), 0.2)
            for command in self.controller.update(self.t, hand, self.volume):
                if command.kind == "volume":
                    self.volume = command.value
                self.log.append((self.t, command))
            self.t += self.dt
        return [c.action or c.kind for _, c in self.log[start:]]

    def enable(self):
        assert self.play("ok_sign", 1.2) == ["enabled"]
        self.play(None, 0.4)
        return self


def test_nothing_happens_before_activation():
    player = Player()
    for pose in ("open_palm", "fist", "index_up", "two_fingers", "call_me"):
        assert player.play(pose, 4) == []


def test_activation_toggles_and_needs_release():
    player = Player()
    assert player.play("ok_sign", 5) == ["enabled"]  # holding on does not toggle again
    player.play(None, 0.5)
    assert player.play("ok_sign", 1.2) == ["paused"]
    assert player.play("fist", 2) == []


@pytest.mark.parametrize(("pose", "action"), [("fist", "mute"), ("open_palm", "play_pause")])
def test_one_shot_fires_once_per_hold(pose, action):
    player = Player().enable()
    assert player.play(pose, 4) == [action]
    player.play(None, 1)
    assert player.play(pose, 1) == [action]


def test_short_or_flickering_pose_is_ignored():
    player = Player().enable()
    assert player.play("fist", 0.3) == []
    for _ in range(20):
        assert player.play("unknown", 0.2) + player.play("fist", 0.4) == []


def test_brief_tracking_loss_does_not_retrigger():
    player = Player().enable()
    assert player.play("fist", 1) == ["mute"]
    player.play(None, 0.12)
    assert player.play("fist", 2) == []


def test_cooldown_between_actions():
    player = Player().enable()
    player.play("fist", 0.8)
    player.play("open_palm", 2)
    times = [t for t, c in player.log if c.kind == "action"]
    assert len(times) == 2 and times[1] - times[0] >= 1.0


@pytest.mark.parametrize("fps", [10, 15, 30, 60])
def test_hold_time_does_not_depend_on_fps(fps):
    player = Player(fps=fps).enable()
    start = player.t
    player.play("fist", 2)
    fired = player.log[-1][0] - start
    assert 0.5 <= fired <= 0.62 + 2 / fps


def test_lock_needs_three_seconds_and_can_be_cancelled():
    player = Player().enable()
    assert player.play("call_me", 2.8) == []
    assert 0.8 < player.controller.progress < 1
    assert player.controller.pending_action == "lock_screen"
    assert player.play(None, 1) == []
    assert player.controller.progress == 0
    assert player.play("call_me", 3.5) == ["lock_screen"]


def test_brightness_steps_repeat_while_held():
    player = Player().enable()
    actions = player.play("two_fingers", 3.0)
    assert set(actions) == {"brightness_up"} and 3 <= len(actions) <= 4
    assert set(player.play("three_fingers", 1.5)) == {"brightness_down"}


def test_volume_follows_the_hand_continuously():
    player = Player(volume=50).enable()
    player.play("index_up", 0.5)
    assert player.play("index_up", 1.5, y=(0.5, 0.35)).count("volume") > 8
    player.play("index_up", 1, y=(0.35, 0.35))
    assert abs(player.volume - 83) <= 2  # 0.15 of the height / 0.45 = 33 points
    player.play("index_up", 1.5, y=(0.35, 0.5))
    player.play("index_up", 1)
    assert abs(player.volume - 50) <= 2


def test_volume_is_smooth_limited_and_rate_limited():
    player = Player(volume=50).enable()
    player.play("index_up", 0.5)
    start = len(player.log)
    player.play("index_up", 2, y=(0.1, 0.1))  # sudden jump to the top
    entries = player.log[start:]
    values = [c.value for _, c in entries]
    assert values == sorted(values) and values[-1] == 100
    assert values[0] < 75  # no jump in one go
    assert all(b - a >= 1 / 15 - 1e-9 for (a, _), (b, _) in
               itertools.pairwise(entries))


def test_volume_has_no_dead_stroke_after_the_limit():
    player = Player(volume=90).enable()
    player.play("index_up", 0.5)
    player.play("index_up", 1.5, y=(0.5, 0.1))  # far past 100 %
    assert player.volume == 100
    player.play("index_up", 1, y=(0.1, 0.19))
    assert player.volume <= 90


def test_volume_ignores_trembling_and_unknown_volume():
    player = Player().enable()
    player.play("index_up", 0.5)
    assert player.play("index_up", 1, y=(0.5, 0.503)) == []
    assert Player(volume=None).enable().play("index_up", 2, y=(0.5, 0.2)) == []


def test_swipes_change_track_without_play_pause():
    player = Player().enable()
    player.play("open_palm", 0.2, x=(0.3, 0.3))
    assert player.play("open_palm", 0.35, x=(0.3, 0.9)) == ["next_track"]
    assert player.play("open_palm", 2, x=(0.9, 0.9)) == []  # still the same palm
    player.play(None, 0.5)
    player.play("open_palm", 0.2, x=(0.9, 0.9))
    assert player.play("open_palm", 0.35, x=(0.9, 0.3)) == ["previous_track"]


def test_slow_or_vertical_moves_are_not_swipes():
    player = Player().enable()
    assert player.play("open_palm", 4, x=(0.2, 1.0)) in ([], ["play_pause"])
    player.play(None, 1)
    assert "next_track" not in player.play("open_palm", 0.4, x=(0.5, 0.6), y=(0.1, 0.9))


def test_pauses_by_itself_without_hand():
    player = Player().enable()
    assert player.play(None, 16) == ["paused"]
    assert not player.controller.enabled


def test_mapping_is_configurable():
    mapping = {**Config().mapping, "fist": "none", "swipe_right": "next_slide",
               "two_fingers": "mute"}
    player = Player(replace(Config(), mapping=mapping)).enable()
    assert player.play("fist", 2) == []
    assert player.play("two_fingers", 2) == ["mute"]
    player.play(None, 1)
    player.play("open_palm", 0.2, x=(0.3, 0.3))
    assert player.play("open_palm", 0.35, x=(0.3, 0.9)) == ["next_slide"]
