"""Drawing helpers on BGR images, with real fonts (accents) through Pillow."""

from __future__ import annotations

import functools
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

Color = tuple[int, int, int]  # BGR

WHITE: Color = (245, 245, 245)
GREY: Color = (170, 170, 170)
GOLD: Color = (76, 168, 201)
GREEN: Color = (120, 210, 90)
RED: Color = (80, 80, 235)
BLUE: Color = (235, 170, 70)
DARK: Color = (28, 24, 22)

_FONT_FILES = ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf",
               "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
               "/System/Library/Fonts/Helvetica.ttc")


@functools.lru_cache(maxsize=16)
def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in _FONT_FILES:
        if Path(name).exists():
            return ImageFont.truetype(name, size)
    return ImageFont.load_default(size)


@functools.lru_cache(maxsize=512)
def _text_mask(text: str, size: int) -> np.ndarray:
    """Rendered text as a float alpha mask; cached because most labels repeat."""
    font = _font(size)
    left, _, right, _ = font.getbbox(text)
    image = Image.new("L", (max(1, int(right - left) + 2), int(size * 1.4)))
    ImageDraw.Draw(image).text((-left, 0), text, font=font, fill=255)
    return np.asarray(image, dtype=np.float32)[..., None] / 255


def text_width(text: str, size: int) -> int:
    return int(_text_mask(text, size).shape[1])


def put_text(image: np.ndarray, text: str, x: int, y: int, size: int = 20,
             color: Color = WHITE, center: bool = False) -> None:
    """Draw ``text`` with its top-left (or top-centre) corner at ``x, y``; clips at borders."""
    if not text:
        return
    mask = _text_mask(text, size)
    if center:
        x -= mask.shape[1] // 2
    x0, y0 = max(x, 0), max(y, 0)
    x1 = min(x + mask.shape[1], image.shape[1])
    y1 = min(y + mask.shape[0], image.shape[0])
    if x1 <= x0 or y1 <= y0:
        return
    alpha = mask[y0 - y:y1 - y, x0 - x:x1 - x]
    area = image[y0:y1, x0:x1]
    area[:] = (area * (1 - alpha) + np.array(color, np.float32) * alpha).astype(np.uint8)


def wrap(text: str, size: int, width: int) -> list[str]:
    """Split ``text`` into lines that fit ``width`` pixels."""
    lines: list[str] = []
    for word in text.split():
        if lines and text_width(f"{lines[-1]} {word}", size) <= width:
            lines[-1] += f" {word}"
        else:
            lines.append(word)
    return lines


def panel(image: np.ndarray, x: int, y: int, w: int, h: int, opacity: float = 0.65) -> None:
    """Translucent dark rectangle."""
    area = image[max(y, 0):y + h, max(x, 0):x + w]
    if area.size:
        cv2.addWeighted(area, 1 - opacity, np.full_like(area, DARK), opacity, 0, dst=area)


def bar(image: np.ndarray, x: int, y: int, w: int, h: int, value: float, color: Color) -> None:
    """Progress bar; ``value`` between 0 and 1."""
    cv2.rectangle(image, (x, y), (x + w, y + h), (70, 66, 62), -1)
    filled = int(w * min(max(value, 0.0), 1.0))
    if filled:
        cv2.rectangle(image, (x, y), (x + filled, y + h), color, -1)


def ring(image: np.ndarray, x: int, y: int, radius: int, value: float, color: Color) -> None:
    """Circular hold indicator."""
    cv2.circle(image, (x, y), radius, (70, 66, 62), 5, cv2.LINE_AA)
    cv2.ellipse(image, (x, y), (radius, radius), -90, 0, 360 * value, color, 5, cv2.LINE_AA)
