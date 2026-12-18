"""Colour ramps: one for cell states, one for the visit-count heat map.

Cell states are integers, so state colours are derived rather than typed out: a
hue ramp gives a 4-state turmite distinct colours while letting the 2-state
"LR" ant stay a clean two-colour scheme. State 0 is deliberately absent -- an
untouched cell is the canvas background, not a colour.

The second ramp answers a different question. A cell's *state* is what it is
right now; its *visit count* is its history, and only the history shows the
structure of a run once the pattern has grown -- a Langton highway is nearly
invisible on the state ramp (mostly state 0, cycling every other visit) and
obvious on the heat one. That ramp lives here for the same reason the state ramp
does: it is a derivation nobody typed, and it has to stay Qt-free so it can be
tested without a display. What a visit count means on that ramp is the user's
business, so the heat functions take an optional *transform* -- the compiled
``range(x) = ...`` of ``model/heat_range.py`` -- and only place its result on the
scale; the arithmetic itself, and the whitelist that keeps typed text from running
code, live in the model layer.

Lives in `utility` rather than `model` because it is the *derivation*: a ramp no
one asked for, invented from the ruleset's length. The model owns the overrides a
user picks over the top of it (LangtonAntModel.set_cell_color), because those have
to survive a Clear and a preset reload; this function stays a pure display helper
that knows nothing about either. It stays Qt-free so the model/view boundary can be
tested without a QApplication.
"""

from __future__ import annotations

import colorsys
import math
from collections.abc import Callable

#: What an untouched cell looks like: the canvas itself, not a state colour.
#: Here rather than only in ``view/grid_view.py`` because the model has to know
#: it too -- a picked blank colour is an override on the model, and "is this
#: canvas still the default?" is a question both layers ask.
DEFAULT_BLANK_COLOR: str = "#ffffff"

# Identity colours, used for the ant markers and as the state-1 colour.
ANT_PALETTE: tuple[str, ...] = (
    "#c0392b",  # red
    "#2980b9",  # blue
    "#27ae60",  # green
    "#8e44ad",  # purple
    "#d35400",  # orange
    "#16a085",  # teal
)


def ant_color(index: int = 0) -> str:
    """Palette colour for ant *index*, cycling if you add many."""
    return ANT_PALETTE[index % len(ANT_PALETTE)]


def state_palette(states: int, saturation: float = 0.72, value: float = 0.9) -> tuple[str, ...]:
    """Build one colour for each *reachable non-zero* state.

    ``len(ruleset)`` is the state count, and a cell cycling through
    ``states`` values passes through states ``1 .. states-1`` before wrapping
    to 0, so exactly ``states - 1`` colours are needed. The returned tuple is
    indexed by ``state - 1``.
    """
    if states < 1:
        raise ValueError("states must be >= 1")
    if states == 1:
        return (ANT_PALETTE[0],)

    colours: list[str] = []
    for state in range(1, states):
        hue = (state - 1) / max(states - 1, 1)
        r, g, b = colorsys.hsv_to_rgb(hue, saturation, value)
        colours.append(f"#{round(r * 255):02x}{round(g * 255):02x}{round(b * 255):02x}")
    return tuple(colours)


# ---- the visit-count heat map ------------------------------------------------

#: The hue the coolest visited cell gets. Blue rather than the state ramp's
#: start-of-ramp red, so the two ramps cannot be mistaken for one another when a
#: user flips between them, and cool-so-hot reading the way a heat map reads.
HEAT_COLD_HUE: float = 0.62

#: The hue the busiest cell in the run gets. The ramp walks from the cold hue down
#: to this one -- through green and yellow to red -- which is the direction a heat
#: map is read in.
HEAT_HOT_HUE: float = 0.0

#: How loud the two ends of the ramp are. The cold end is a pale wash, so a cell
#: visited once reads as "something has been here" rather than as a coloured tile
#: competing with the ant markers; the hot end is the saturated, slightly darkened
#: opposite, so the busiest cells pull the eye without going black.
HEAT_COLD_SATURATION: float = 0.30
HEAT_HOT_SATURATION: float = 0.90
HEAT_COLD_VALUE: float = 0.95
HEAT_HOT_VALUE: float = 0.85


def heat_intensity(
    visit_count: int,
    max_visits: int,
    transform: Callable[[float], float] | None = None,
) -> float:
    """Where *visit_count* sits between one visit and the busiest cell.

    ``0.0`` is the coldest colour the map can paint and ``1.0`` the hottest. The
    interpolation is linear, in visits, because that is the reading a heat map gets
    asked for: a cell stood on half as often as the busiest one sits halfway up the
    ramp, so the gradient on the canvas *is* the structure of the run instead of a
    re-bucketing of it. Cutting the ramp into bands and computing a visit range for
    each one hid that gradient -- every colour covered a range the reader had to
    guess inside, and a cell near a boundary looked like a different kind of cell
    from its neighbour.

    *max_visits* is the busiest cell in the run as of right now. ``World.step_cell``
    keeps that number per step, in the same place it counts the visit it just made,
    so the scale cannot fall behind the pattern it colours and no pass over the cell
    dict is needed to answer one number.

    *transform* is the run's range function -- ``x`` for the linear ramp above, or
    ``sqrt(x)``, ``log(x)``, ``pow(x, 0.25)`` -- applied to each count *before* it is
    placed on the scale, so the user decides what spacing means. ``log(x)`` is the
    case that matters: a spiral's traffic roughly halves per ring, so on ``x`` the
    outer rings crowd into the same cold wash, while on ``log(x)`` each halving costs
    a constant step and the rings separate. The two ends stay anchored either way --
    one visit is ``0.0`` and the busiest cell ``1.0`` -- because a range function
    rescales the *spacing* between counts, not which cell is the hottest. A function
    that is flat over the run (``0``, ``min(x, 8)`` once the busiest cell passes 8)
    leaves the scale no span to divide by, and every cell then sits cold rather than
    the map guessing; :meth:`model.heat_range.HeatRange.evaluates_over` is what stops
    a function that cannot be evaluated here from being chosen at all.

    A run whose busiest cell has been visited once -- or not at all -- has no range
    to spread over, and every visited cell then sits at the cold end rather than the
    hot one: the lone busy cell stays the quiet wash it already was, and the colours
    start arriving as soon as there is a second count to compare it against.

    A count at or below zero is off the ramp altogether; :func:`heat_color` handles
    that case without ever asking for an intensity.
    """
    if max_visits < 0:
        raise ValueError("max_visits must be >= 0")
    if visit_count <= 0 or max_visits <= 1:
        return 0.0
    if transform is None:
        return min(1.0, (visit_count - 1) / (max_visits - 1))
    cold = _apply_range(transform, 1.0)
    hot = _apply_range(transform, float(max_visits))
    here = _apply_range(transform, float(visit_count))
    span = hot - cold
    if span == 0.0 or not math.isfinite(span) or not math.isfinite(here):
        return 0.0
    return min(1.0, max(0.0, (here - cold) / span))


def _apply_range(transform: Callable[[float], float], visit_count: float) -> float:
    """One application of a range function, with a failure reported as NaN.

    ``model.heat_range.HeatRange.value`` already turns its own arithmetic errors into
    NaN, so this is a second net rather than the primary one -- and it is worth having,
    because *transform* is any callable the caller hands over and a raise in the middle
    of a repaint would take the window down over a slip of the pen in a text field.
    """
    try:
        return float(transform(visit_count))
    except (ArithmeticError, TypeError, ValueError):
        return math.nan


def heat_ramp_color(intensity: float) -> str:
    """The ramp's own colour at an *intensity*, with no visit count in sight.

    Split out from :func:`heat_color` because the two steps are separately
    meaningful: where a count sits on the scale, and what the scale looks like
    there. Sampling this at ``0.0``, ``0.5`` and ``1.0`` is how the legend and the
    tests describe the ramp without inventing a visit count to hang the sample on.

    Both ends are colours. Only a cell never visited has none, and that is decided
    by :func:`heat_color`, which asks for no intensity at all.
    """
    if not 0.0 <= intensity <= 1.0:
        raise ValueError(f"intensity must lie between 0.0 and 1.0, got {intensity!r}")
    hue = HEAT_COLD_HUE + (HEAT_HOT_HUE - HEAT_COLD_HUE) * intensity
    saturation = HEAT_COLD_SATURATION + (HEAT_HOT_SATURATION - HEAT_COLD_SATURATION) * intensity
    value = HEAT_COLD_VALUE + (HEAT_HOT_VALUE - HEAT_COLD_VALUE) * intensity
    r, g, b = colorsys.hsv_to_rgb(hue, saturation, value)
    return f"#{round(r * 255):02x}{round(g * 255):02x}{round(b * 255):02x}"


def heat_color(
    visit_count: int,
    max_visits: int,
    transform: Callable[[float], float] | None = None,
) -> str:
    """One cell's heat-map colour, or ``""`` for a cell never visited.

    Cold-to-hot means cold-to-hot twice over: the hue walks from blue through green
    to red, and the cold end is also a pale wash rather than a solid block. Every
    colour in between is interpolated straight from the visit count, so two cells
    whose counts are close look alike and two far apart do not -- which is the whole
    reason the map replaced a stepped one. *transform*, when given, is the run's
    range function, applied to the count before it is placed on the ramp; see
    :func:`heat_intensity`.

    ``""`` matches ``LangtonAntModel.cell_color`` for state 0, and the canvas reads
    it the same way: no item at all, so the cells the pattern has not reached stay
    the background rather than becoming the bottom of the ramp. A range function
    cannot change that: a cell with no visits has no place on any scale of visits.
    """
    if visit_count <= 0:
        return ""
    return heat_ramp_color(heat_intensity(visit_count, max_visits, transform))
