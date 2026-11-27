"""Picture for the status display (F04): state, round, Delta E, reason.

Drawn with the built-in fonts of OpenCV, which is a core dependency already,
so the picture can be tested without hardware and without another library.
OpenCV 5 draws German umlauts itself. OpenCV 4 only has ASCII stroke fonts:
there an umlaut is drawn as the base letter with two dots above it. Which
case applies is tested once by drawing. Other characters become "?".
"""

from __future__ import annotations

import functools

import cv2
import numpy as np

from klex.hal.interfaces import DisplayStatus

FONT = cv2.FONT_HERSHEY_SIMPLEX
BACKGROUND = (0, 0, 0)
TEXT = (255, 255, 255)
DIM = (170, 170, 170)
ALERT = (255, 80, 60)

# The German name of the abort state (F03). Written out here because the
# hardware layer does not import the control layer. Every fault ends in this
# state too (F63), so it is the one state drawn in the alert colour.
ABORT_STATE = "Abbruch"

_UMLAUTS = {"ä": "a", "ö": "o", "ü": "u", "Ä": "A", "Ö": "O", "Ü": "U"}
# Heights of the Hershey simplex letters at scale 1, in pixels above the baseline.
_CAP_HEIGHT = 22
_X_HEIGHT = 14


@functools.cache
def _draws_umlauts() -> bool:
    def drawn(text: str) -> np.ndarray:
        image = np.zeros((48, 48), dtype=np.uint8)
        cv2.putText(image, text, (4, 40), FONT, 1.0, 255, 2)
        return image

    return bool((drawn("ü") != drawn("u")).any())


def _plain(text: str) -> str:
    """The text as it is handed to OpenCV."""
    if _draws_umlauts():
        return "".join(c if 32 <= ord(c) < 127 or c in _UMLAUTS or c == "é" else "?" for c in text)
    return "".join(_UMLAUTS.get(c, c if 32 <= ord(c) < 127 else "?") for c in text)


def text_width(text: str, scale: float, thickness: int) -> int:
    return cv2.getTextSize(_plain(text), FONT, scale, thickness)[0][0]


def draw_text(
    image: np.ndarray,
    text: str,
    x: int,
    baseline: int,
    scale: float,
    colour: tuple[int, int, int],
    thickness: int,
) -> None:
    plain = _plain(text)
    cv2.putText(image, plain, (x, baseline), FONT, scale, colour, thickness, cv2.LINE_AA)
    if _draws_umlauts():
        return
    for index, char in enumerate(text):
        if char not in _UMLAUTS:
            continue
        left = x + text_width(plain[:index], scale, thickness)
        width = text_width(plain[index], scale, thickness)
        height = _CAP_HEIGHT if char.isupper() else _X_HEIGHT
        y = round(baseline - (height + 5) * scale)
        radius = max(1, round(1.6 * scale))
        for share in (0.32, 0.68):
            centre = (round(left + width * share), y)
            cv2.circle(image, centre, radius, colour, -1, cv2.LINE_AA)


def fit_scale(text: str, max_width: int, max_scale: float, thickness: int) -> float:
    """Largest scale up to ``max_scale`` at which ``text`` fits the width."""
    width = text_width(text, max_scale, thickness)
    return max_scale if width <= max_width else max_scale * max_width / width


def wrap(text: str, max_width: int, scale: float, thickness: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in text.split():
        candidate = f"{current} {word}".strip()
        if current and text_width(candidate, scale, thickness) > max_width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def render_status(status: DisplayStatus, width: int = 240, height: int = 240) -> np.ndarray:
    """RGB picture, ``uint8``, shape (height, width, 3)."""
    image = np.zeros((height, width, 3), dtype=np.uint8)
    image[:] = BACKGROUND
    unit = min(width, height) / 240
    margin = round(12 * unit)
    inner = width - 2 * margin
    # A reason alone is no alarm: "Fertig" carries one as well (target reached).
    alert = status.state == ABORT_STATE

    # State name: the largest line, it is what one reads from across the room.
    thick = max(2, round(3 * unit))
    scale = fit_scale(status.state, inner, 1.6 * unit, thick)
    baseline = round(56 * unit)
    draw_text(image, status.state, margin, baseline, scale, ALERT if alert else TEXT, thick)
    cv2.line(
        image,
        (margin, round(74 * unit)),
        (width - margin, round(74 * unit)),
        ALERT if alert else DIM,
        max(1, round(2 * unit)),
    )

    thin = max(1, round(2 * unit))
    rows: list[tuple[str, str]] = []
    if status.round is not None:
        value = f"{status.round}/{status.max_rounds}" if status.max_rounds else f"{status.round}"
        rows.append(("Durchgang", value))
    if status.delta_e is not None:
        rows.append(("Delta E", f"{status.delta_e:.1f}"))
    y = round(112 * unit)
    for label, value in rows:
        draw_text(image, label, margin, y, 0.62 * unit, DIM, max(1, round(1 * unit)))
        value_scale = fit_scale(value, inner // 2, 1.05 * unit, thin)
        value_x = width - margin - text_width(value, value_scale, thin)
        draw_text(image, value, value_x, y, value_scale, TEXT, thin)
        y += round(40 * unit)

    if status.reason:
        reason_scale = 0.68 * unit
        lines = wrap(status.reason, inner, reason_scale, thin)
        line_height = round(27 * unit)
        room = max(1, (height - margin - y + line_height) // line_height)
        if len(lines) > room:
            lines = lines[:room]
            lines[-1] = lines[-1].rstrip(".") + "..."
        for line in lines:
            line_scale = fit_scale(line, inner, reason_scale, thin)
            draw_text(image, line, margin, y, line_scale, ALERT if alert else TEXT, thin)
            y += line_height
    return image


def to_rgb565(image: np.ndarray) -> bytes:
    """Pack an RGB picture into 16 bits per pixel, high byte first."""
    pixels = image.astype(np.uint16)
    packed = ((pixels[..., 0] & 0xF8) << 8) | ((pixels[..., 1] & 0xFC) << 3) | (pixels[..., 2] >> 3)
    return packed.astype(">u2").tobytes()
