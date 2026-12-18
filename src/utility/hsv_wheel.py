"""Colour-wheel maths for the per-state colour picker -- deliberately Qt-free.

A circular HSV picker is mostly arithmetic: where is the hue ring, what hue does
this pixel sit on, where is the saturation/value square, what SV does this pixel
mean. Putting that in ``utility`` keeps the widget a thin skin over tested maths,
so the geometry can never drift between painting and hit-testing (both ask
``layout_for``) and so the whole thing is covered by headless tests that import
no Qt at all -- the project's standing testing thesis.

Conventions (the widget paints to match these, and only these):

* ``hue_degrees`` is measured **clockwise on screen** from 3 o'clock, so red is
  at 3 o'clock and the hue grows as the finger travels clockwise: 0 red, 60
  yellow, 120 green, 180 cyan, 240 blue, 300 magenta.
* Inside the SV square, saturation grows to the right and value grows upward.
* All three HSV components are floats in 0..1; all hex strings are ``#rrggbb``.
"""

from __future__ import annotations

import colorsys
import math
from dataclasses import dataclass

__all__ = [
    "WheelLayout",
    "hex_to_hsv",
    "hsv_to_hex",
    "layout_for",
    "ring_hit_test",
    "sv_hit_test",
]


@dataclass(frozen=True)
class WheelLayout:
    """Every radius the picker needs, derived once from its pixel size.

    ``square`` is the largest square that fits inside the hue ring, stored as
    ``(left, top, side)`` in the same widget coordinates the painter uses.
    """

    center_x: float
    center_y: float
    outer_radius: float
    inner_radius: float
    square_left: float
    square_top: float
    square_side: float

    @property
    def square_right(self) -> float:
        return self.square_left + self.square_side

    @property
    def square_bottom(self) -> float:
        return self.square_top + self.square_side


def normalize_hex(hex_color: str) -> str:
    """Return ``hex_color`` as ``#rrggbb``, lower case.

    Accepts the leading ``#`` or not, and either case. Anything else raises
    ``ValueError`` rather than guessing, because a silently misread colour reads
    to the user as a broken picker.
    """
    text = hex_color.strip().lower()
    if text.startswith("#"):
        text = text[1:]
    if len(text) != 6 or any(c not in "0123456789abcdef" for c in text):
        raise ValueError(f"not a #rrggbb colour: {hex_color!r}")
    return f"#{text}"


def hex_to_rgb(hex_color: str) -> tuple[float, float, float]:
    """``#rrggbb`` -> ``(r, g, b)``, each a float in 0..1."""
    text = normalize_hex(hex_color)  # always exactly "#rrggbb" from here on
    return (
        int(text[1:3], 16) / 255.0,
        int(text[3:5], 16) / 255.0,
        int(text[5:7], 16) / 255.0,
    )


def rgb_to_hex(red: float, green: float, blue: float) -> str:
    """``(r, g, b)`` in 0..1 -> ``#rrggbb``. Values outside 0..1 are clamped."""

    def channel(value: float) -> int:
        return max(0, min(255, int(round(value * 255.0))))

    return f"#{channel(red):02x}{channel(green):02x}{channel(blue):02x}"


def hex_to_hsv(hex_color: str) -> tuple[float, float, float]:
    """``#rrggbb`` -> ``(h, s, v)``, each a float in 0..1.

    A grey or black input has no meaningful hue, so ``colorsys`` reports ``h = 0``
    for it; that is fine -- the picker keeps whatever hue marker it already had
    and only reads the SV change off the square.
    """
    return colorsys.rgb_to_hsv(*hex_to_rgb(hex_color))


def hsv_to_hex(hue: float, saturation: float, value: float) -> str:
    """``(h, s, v)`` in 0..1 -> ``#rrggbb``.

    The hue wraps, so 1.0 is the same colour as 0.0, and out-of-range components
    are clamped rather than rejected -- they arrive from dragging near an edge.
    """
    red, green, blue = colorsys.hsv_to_rgb(hue % 1.0, saturation, value)
    return rgb_to_hex(red, green, blue)


def layout_for(size: int, ring_fraction: float = 0.14) -> WheelLayout:
    """The one geometry source: ring radii and the inscribed SV square.

    ``ring_fraction`` is the ring's thickness as a fraction of the widget size.
    The square is inscribed in the ring's hole, i.e. its half-diagonal is the
    ring's inner radius, which is what makes a finger travelling inward from the
    ring land on a corner of the square instead of in dead space.
    """
    side = float(size)
    center = side / 2.0
    outer = side / 2.0 - 1.0
    inner = max(1.0, outer * (1.0 - ring_fraction))
    half = inner / math.sqrt(2.0)
    return WheelLayout(
        center_x=center,
        center_y=center,
        outer_radius=outer,
        inner_radius=inner,
        square_left=center - half,
        square_top=center - half,
        square_side=2.0 * half,
    )


def ring_hit_test(px: float, py: float, layout: WheelLayout) -> float | None:
    """The hue under ``(px, py)`` in degrees, or ``None`` off the ring.

    ``None`` covers both the hole (that is the SV square's territory) and the
    area outside the ring (a stray press). A press on the ring's edge still
    reads a hue, so the control is not picky about pixel-perfect aim.
    """
    dx = px - layout.center_x
    dy = py - layout.center_y
    distance = math.hypot(dx, dy)
    if distance > layout.outer_radius or distance < layout.inner_radius:
        return None
    # Screen y grows downward, which turns atan2's counter-clockwise angle into
    # a clockwise one -- exactly the convention documented at the top.
    return math.degrees(math.atan2(dy, dx)) % 360.0


def sv_hit_test(px: float, py: float, layout: WheelLayout) -> tuple[float, float] | None:
    """The ``(s, v)`` under ``(px, py)``, or ``None`` if the point is on the ring.

    Anywhere inside the ring's hole counts, with the coordinates clamped at the
    square's edges: a finger just past the edge means full saturation (or zero),
    not a dead zone.
    """
    dx = px - layout.center_x
    dy = py - layout.center_y
    if math.hypot(dx, dy) >= layout.inner_radius:
        return None
    half = layout.square_side / 2.0
    saturation = max(0.0, min(1.0, (dx + half) / layout.square_side))
    value = max(0.0, min(1.0, (half - dy) / layout.square_side))
    return saturation, value
