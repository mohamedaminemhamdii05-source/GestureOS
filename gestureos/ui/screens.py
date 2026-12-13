"""What each application state looks like. Pure drawing: no state is changed here."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import cv2
import numpy as np

from ..i18n import Translator
from .canvas import (
    BLUE,
    GOLD,
    GREEN,
    GREY,
    RED,
    WHITE,
    Color,
    bar,
    panel,
    put_text,
    ring,
    text_width,
    wrap,
)

WIDTH, DEFAULT_HEIGHT = 960, 720
_HAND_LINKS = ((0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10),
               (10, 11), (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18),
               (18, 19), (19, 20), (0, 17))


@dataclass
class HudState:
    user: str
    pose: str
    enabled: bool
    pending: str
    progress: float
    lock_seconds: float
    volume: int | None
    muted: bool | None
    brightness: int | None
    fps: float
    demo: bool
    help_rows: Sequence[tuple[str, str]]  # empty when help is hidden


def background(mirrored: np.ndarray | None) -> np.ndarray:
    """Window-sized copy of the camera picture, or a plain background."""
    if mirrored is None:
        return np.full((DEFAULT_HEIGHT, WIDTH, 3), (34, 30, 28), np.uint8)
    height = round(mirrored.shape[0] * WIDTH / mirrored.shape[1])
    return cv2.resize(mirrored, (WIDTH, height), interpolation=cv2.INTER_LINEAR)


def draw_message(image: np.ndarray, text: str, color: Color = WHITE) -> None:
    """Banner near the bottom of the window."""
    lines = wrap(text, 24, image.shape[1] - 120)
    width = max(text_width(line, 24) for line in lines) + 40
    top = image.shape[0] - 70 - 34 * len(lines)
    panel(image, (image.shape[1] - width) // 2, top - 8, width, 34 * len(lines) + 18, 0.8)
    for i, line in enumerate(lines):
        put_text(image, line, image.shape[1] // 2, top + 34 * i, 24, color, center=True)


def draw_dialog(image: np.ndarray, title: str, lines: Sequence[str], entry: str | None = None,
                footer: str = "", error: str = "") -> None:
    """Centred dialog with an optional text field."""
    width = min(760, image.shape[1] - 40)
    body = [part for line in lines for part in wrap(line, 22, width - 60)]
    height = 110 + 32 * len(body) + (64 if entry is not None else 0) + (34 if error else 0)
    x, y = (image.shape[1] - width) // 2, max(10, (image.shape[0] - height) // 2)
    panel(image, x, y, width, height, 0.88)
    put_text(image, title, x + 30, y + 16, 30, GOLD)
    cursor = y + 64
    for line in body:
        put_text(image, line, x + 30, cursor, 22)
        cursor += 32
    if entry is not None:
        cv2.rectangle(image, (x + 30, cursor + 8), (x + width - 30, cursor + 52), GOLD, 1)
        put_text(image, entry + "_", x + 42, cursor + 12, 26)
        cursor += 64
    if error:
        put_text(image, error, x + 30, cursor, 22, RED)
    put_text(image, footer, x + 30, y + height - 34, 18, GREY)


def draw_face_prompt(image: np.ndarray, box: tuple[int, int, int, int] | None, scale: float,
                     title: str, hint: str, progress: float, color: Color = GOLD) -> None:
    """Face frame plus a large instruction, for login and enrolment."""
    if box:
        x, y, w, h = (int(v * scale) for v in box)
        cv2.rectangle(image, (x, y), (x + w, y + h), color, 2, cv2.LINE_AA)
    panel(image, 0, 0, image.shape[1], 104, 0.75)
    put_text(image, title, image.shape[1] // 2, 10, 24, GREY, center=True)
    put_text(image, hint, image.shape[1] // 2, 42, 34, WHITE, center=True)
    bar(image, 0, 100, image.shape[1], 4, progress, color)


def draw_hand(image: np.ndarray, pixels: np.ndarray, scale: float, active: bool) -> None:
    """Hand skeleton."""
    points = [(int(x * scale), int(y * scale)) for x, y in pixels]
    color = GREEN if active else GREY
    for a, b in _HAND_LINKS:
        cv2.line(image, points[a], points[b], color, 2, cv2.LINE_AA)
    for point in points:
        cv2.circle(image, point, 4, WHITE, -1, cv2.LINE_AA)


def _level(image: np.ndarray, tr: Translator, key: str, value: int | None, y: int,
           color: Color, suffix: str = "") -> None:
    put_text(image, tr(key), 24, y, 17, GREY)
    if value is None:
        put_text(image, tr("unavailable"), 130, y, 17, RED)
        return
    bar(image, 130, y + 7, 130, 10, value / 100, color)
    put_text(image, f"{value} % {suffix}", 270, y, 17)


def draw_hud(image: np.ndarray, hud: HudState, tr: Translator) -> None:
    """Main screen overlay."""
    panel(image, 10, 10, 390, 166)
    put_text(image, tr("demo") if hud.demo else f"{tr('user')} : {hud.user}", 24, 16, 20, GOLD)
    put_text(image, tr("gestures_on" if hud.enabled else "gestures_off"), 24, 46, 20,
             GREEN if hud.enabled else RED)
    put_text(image, f"{tr('gesture')} : {tr('pose_' + hud.pose)}", 24, 76, 18)
    _level(image, tr, "volume", hud.volume, 108, RED if hud.muted else GREEN,
           tr("muted") if hud.muted else "")
    _level(image, tr, "brightness", hud.brightness, 138, BLUE)
    put_text(image, f"{hud.fps:.0f} FPS", image.shape[1] - 80, 12, 18, GREY)

    if hud.pending and hud.progress > 0:
        center = image.shape[1] // 2
        if hud.pending == "lock_screen":
            panel(image, 0, 200, image.shape[1], 70, 0.8)
            put_text(image, tr("lock_countdown", s=int(hud.lock_seconds) + 1), center, 214, 30,
                     RED, center=True)
        ring(image, center, 340, 42, hud.progress, GOLD)
        put_text(image, tr("act_" + hud.pending), center, 396, 24, center=True)
    elif not hud.enabled:
        put_text(image, tr("how_enable"), image.shape[1] // 2, 200, 28, GOLD, center=True)

    if hud.help_rows and hud.pending != "lock_screen":  # keep the countdown readable
        x = image.shape[1] - 440
        panel(image, x, 44, 430, 20 + 28 * len(hud.help_rows), 0.8)
        for i, (gesture, action) in enumerate(hud.help_rows):
            put_text(image, gesture, x + 14, 54 + 28 * i, 18, GOLD)
            put_text(image, action, x + 190, 54 + 28 * i, 18)
    panel(image, 0, image.shape[0] - 30, image.shape[1], 30)
    put_text(image, tr("hud_keys"), 14, image.shape[0] - 27, 16, GREY)
