"""Tests for the derived colour ramps in ``utility/palette.py``.

The state ramp has always been covered indirectly, by the model and legend tests
that read its colours back out. The heat ramp gets its own file because its
behaviour is arithmetic rather than a lookup: where the scale ends, how a visit
count maps onto it, and what colours the map is allowed to show. Those are the
decisions a heat map is judged by -- a ramp measured against a maximum the run has
already walked past, or one that turns a gradient back into a handful of buckets a
reader has to place by eye -- and none of them are visible without asking the maths
directly.

Qt-free, so it runs with no display, in the same guard that keeps ``utility``
importable without one.
"""

from __future__ import annotations

import colorsys
import math

import pytest

from utility.palette import (
    HEAT_COLD_HUE,
    HEAT_HOT_HUE,
    heat_color,
    heat_intensity,
    heat_ramp_color,
)


def _channels(hex_color: str) -> tuple[int, int, int]:
    """``#rrggbb`` -> its three channels, for the "is this red or blue?" checks."""
    assert hex_color.startswith("#"), f"not a hex colour: {hex_color!r}"
    assert len(hex_color) == 7, f"not a hex colour: {hex_color!r}"
    return tuple(int(hex_color[start:start + 2], 16) for start in (1, 3, 5))


def _hue(hex_color: str) -> float:
    """The hue a colour was painted with.

    The ramp is an interpolation of hue, so this is the quantity its own definition
    is written in -- and the only one that reads the same way at both ends. (Red minus
    blue does not: the cold end moves towards green before it moves towards red.)
    """
    r, g, b = (channel / 255 for channel in _channels(hex_color))
    return colorsys.rgb_to_hsv(r, g, b)[0]


class TestHeatIntensity:
    """The mapping from a visit count to a place on the ramp."""

    def test_one_visit_is_the_bottom_of_the_ramp(self) -> None:
        assert heat_intensity(1, 100) == 0.0

    def test_the_busiest_cell_is_the_top_of_it(self) -> None:
        assert heat_intensity(100, 100) == 1.0
        assert heat_intensity(2, 2) == 1.0

    def test_half_the_visits_is_halfway_up_the_ramp(self) -> None:
        """Linear, which is the whole point of the change.

        A cell stood on halfway as often as the busiest one sits halfway along the
        ramp, so the gradient on the canvas is the run's own shape rather than a
        re-bucketing of it that the reader has to decode against a legend.
        """
        assert heat_intensity(6, 11) == pytest.approx(0.5)
        assert heat_intensity(51, 101) == pytest.approx(0.5)

    def test_one_more_visit_costs_the_same_whatever_the_scale(self) -> None:
        """The step between two adjacent counts is the same at the top as the bottom.

        A log scale spends its colours on the low end and flattens the high end, which
        is the opposite of a readable gradient: two cells at a quarter and a half of
        the busiest cell's visits would come out nearly the same colour.
        """
        low = heat_intensity(2, 100) - heat_intensity(1, 100)
        high = heat_intensity(100, 100) - heat_intensity(99, 100)
        assert low == pytest.approx(high)

    def test_growing_counts_never_cool_a_cell(self) -> None:
        values = [heat_intensity(count, 200) for count in range(1, 201)]
        assert all(
            later >= earlier for earlier, later in zip(values, values[1:], strict=False)
        )

    def test_a_cell_never_visited_is_off_the_ramp(self) -> None:
        assert heat_intensity(0, 100) == 0.0
        assert heat_intensity(-5, 100) == 0.0

    def test_a_count_past_the_top_clamps_rather_than_rises(self) -> None:
        """Nothing can outrun the maximum -- it is the maximum -- but say so plainly."""
        assert heat_intensity(5_000, 100) == 1.0

    def test_a_run_with_one_visit_count_has_no_range_to_spread_over(self) -> None:
        """The lone busy cell stays the cold wash it was, rather than going red.

        With one visit anywhere in the run, every visited cell is both the coldest and
        the hottest cell there is. Starting the map at the hot end would make the first
        cell of a run flash red and cool to blue on the next step, so the ramp starts
        cold and the colours arrive as soon as there is a second count to compare with.
        """
        assert heat_intensity(1, 1) == 0.0
        assert heat_intensity(1, 0) == 0.0

    def test_a_negative_maximum_is_refused(self) -> None:
        with pytest.raises(ValueError):
            heat_intensity(1, -1)


class TestHeatRampColor:
    """The ramp itself: what a place on it looks like."""

    def test_every_place_on_the_ramp_is_a_colour(self) -> None:
        """Both ends included. The banded ramp made 0.0 mean "no colour at all", and
        a gradient's bottom end is a colour like any other."""
        for intensity in (0.0, 0.25, 0.5, 0.75, 1.0):
            colour = heat_ramp_color(intensity)
            assert colour.startswith("#") and len(colour) == 7

    def test_the_ramp_hue_runs_from_the_cold_constant_down_to_the_hot_one(self) -> None:
        assert _hue(heat_ramp_color(0.0)) == pytest.approx(HEAT_COLD_HUE, abs=0.01)
        assert _hue(heat_ramp_color(1.0)) == pytest.approx(HEAT_HOT_HUE, abs=0.01)

    def test_the_ramp_hue_never_walks_backwards(self) -> None:
        hues = [round(_hue(heat_ramp_color(step / 20)), 3) for step in range(21)]
        assert all(later <= earlier for earlier, later in zip(hues, hues[1:], strict=False))

    def test_the_cold_end_is_a_wash_beside_the_hot_end(self) -> None:
        """One visit reads as "something has been here", not as a loud tile.

        Compared against the top of the ramp rather than against an absolute
        brightness, because the claim is about the scale: the bottom end has to stay
        quiet enough for the hot end to stand out, and light enough to see on white.
        """
        cold = _channels(heat_ramp_color(0.0))
        hot = _channels(heat_ramp_color(1.0))

        def spread(channels: tuple[int, int, int]) -> int:
            return max(channels) - min(channels)

        assert spread(cold) < spread(hot)
        assert min(cold) > 120, "the cold end must stay light enough to read on white"

    @pytest.mark.parametrize("bad", [-0.01, 1.01, -1.0, 2.0])
    def test_an_intensity_off_the_ramp_is_refused(self, bad: float) -> None:
        """The ramp has ends; asking past one is a bug, not a rounding choice."""
        with pytest.raises(ValueError):
            heat_ramp_color(bad)


class TestHeatColor:
    """Both halves together: a visit count, and the run it is measured against."""

    def test_an_unvisited_cell_has_no_colour_at_all(self) -> None:
        """Matches ``cell_color`` for state 0: the canvas shows through."""
        assert heat_color(0, 100) == ""
        assert heat_color(-1, 100) == ""

    def test_the_ramp_colour_at_an_intensity_is_what_a_cell_uses(self) -> None:
        assert heat_color(1, 1_000) == heat_ramp_color(0.0)
        assert heat_color(1_000, 1_000) == heat_ramp_color(1.0)

    def test_the_ramp_runs_cool_to_hot(self) -> None:
        """A cell visited once reads as blue, the busiest cell as red."""
        cold = _channels(heat_color(1, 1_000))
        hot = _channels(heat_color(1_000, 1_000))
        assert max(cold) == cold[2], f"expected a blue low end, got {cold}"
        assert max(hot) == hot[0], f"expected a red top end, got {hot}"

    def test_every_colour_is_a_full_hex(self) -> None:
        for count in (1, 2, 7, 40, 152, 1_000):
            color = heat_color(count, 152)
            assert color.startswith("#") and len(color) == 7
            assert all(character in "0123456789abcdef" for character in color[1:])

    def test_a_gradient_reaches_a_colour_for_every_count(self) -> None:
        """The claim a banded ramp could not make.

        Over a scale of 60 visits, all 60 counts are painted a different colour, and
        the hues come off the ramp in order: the map shows where the traffic in a run
        changes, instead of putting cells into buckets and asking the reader to guess
        where inside a bucket a cell sits.
        """
        colours = [heat_color(count, 60) for count in range(1, 61)]
        assert len(set(colours)) == 60
        hues = [_hue(colour) for colour in colours]
        assert all(later <= earlier for earlier, later in zip(hues, hues[1:], strict=False))
        assert hues[0] > hues[-1]

    def test_a_long_scale_still_separates_the_shape_of_the_run(self) -> None:
        """Past a few hundred counts, neighbours may share a hex -- there are only so
        many -- but a scale that long still paints hundreds of distinct colours, which
        is more separation than any stepped ramp offered and what makes a highway's
        lanes visible.
        """
        colours = {heat_color(count, 1_000) for count in range(1, 1_001)}
        assert len(colours) > 300
        assert heat_color(1, 1_000) != heat_color(500, 1_000) != heat_color(1_000, 1_000)

    def test_the_same_count_cools_as_the_run_grows_past_it(self) -> None:
        """The scale is the run, and a colour says so the moment the run moves.

        Ten visits is the hottest thing in the world while nothing else is busier; by
        the time a cell has been stepped on eighty times, that same ten-visit cell is
        near the cold end. A pinned scale would have kept it red for a while first.
        """
        colours = [heat_color(10, top) for top in (10, 20, 40, 80)]
        hues = [_hue(colour) for colour in colours]
        assert hues[0] == pytest.approx(HEAT_HOT_HUE, abs=0.01)
        assert all(later > earlier for earlier, later in zip(hues, hues[1:], strict=False))

    def test_a_fresh_run_paints_its_footprint_at_the_cold_end(self) -> None:
        assert heat_color(1, 1) == heat_ramp_color(0.0)


def _channel_distance(first: str, second: str) -> int:
    """How far apart two colours look, in channels -- not how far apart they are named.

    The tests about range functions are about what a reader can see, and a difference
    too small to survive rounding to 8 bits is not a difference on screen.
    """
    return sum(abs(a - b) for a, b in zip(_channels(first), _channels(second), strict=True))


class TestHeatRangeTransform:
    """A range function applied to a visit count before it is placed on the ramp.

    The ramp itself is linear -- that is its whole point -- so the only way to ask a
    different question of a run's traffic is to change what a count *means* first.
    ``log(x)`` on a spiral, ``pow(x, 0.25)`` on a highway, ``min(x, 40)`` on a run with
    one screaming cell: the spacing changes, the two ends stay where they are, and the
    map stays a gradient. Those are the invariants that make a typed formula safe to
    read at a glance, along with the two ways a formula can fail -- no value, or no span
    -- and what the ramp does about each.
    """

    def test_the_identity_range_is_the_linear_ramp_it_replaces(self) -> None:
        def identity(x: float) -> float:
            return x

        counts = range(1, 61)
        assert [heat_color(count, 60) for count in counts] == [
            heat_color(count, 60, identity) for count in counts
        ]

    def test_the_two_ends_stay_anchored_whatever_the_function(self) -> None:
        """One visit is cold and the busiest cell hot, for every range.

        A range function rescales the *spacing* between counts, not which cell is the
        hottest, and that is what keeps a legend reading "1-57, coldest to hottest"
        true under any formula the user types.
        """

        def reversed_(x: float) -> float:
            return -x

        def quarter_power(x: float) -> float:
            return x**0.25

        for transform in (math.log, math.sqrt, quarter_power, reversed_):
            for top in (2, 8, 500):
                assert heat_intensity(1, top, transform) == 0.0
                assert heat_intensity(top, top, transform) == 1.0

    def test_log_places_every_halving_the_same_distance_apart(self) -> None:
        """Why ``log(x)`` is the formula for a spiral.

        Traffic that halves per ring lands on a linear ramp as a shrinking sliver of the
        scale; under a logarithm each halving costs a constant step, which is what
        separates the rings into bands a reader can count.
        """
        intensities = [heat_intensity(count, 16, math.log) for count in (1, 2, 4, 8, 16)]
        gaps = [
            later - earlier
            for earlier, later in zip(intensities, intensities[1:], strict=False)
        ]
        assert all(gap == pytest.approx(gaps[0]) for gap in gaps)

    def test_a_root_lifts_the_quiet_cells_up_the_ramp(self) -> None:
        def quarter_power(x: float) -> float:
            return x**0.25

        assert heat_intensity(4, 100, math.sqrt) > heat_intensity(4, 100)
        assert heat_intensity(4, 100, quarter_power) > heat_intensity(4, 100, math.sqrt)

    def test_a_range_function_separates_counts_a_linear_scale_cannot_show(self) -> None:
        """The readability claim, measured rather than asserted in a comment.

        On a 600-visit scale a 1-visit and a 4-visit cell differ by about a unit per
        channel -- a difference no eye sees -- while under ``log(x)`` the same two cells
        differ by tens. That is the whole reason the field exists.
        """
        top = 600
        linear = _channel_distance(heat_color(1, top), heat_color(4, top))
        logged = _channel_distance(
            heat_color(1, top, math.log), heat_color(4, top, math.log)
        )
        assert logged > 10 * linear

    def test_a_map_under_a_range_function_is_still_a_gradient(self) -> None:
        counts = range(1, 201)
        colours = [heat_color(count, 200, math.sqrt) for count in counts]
        assert len(set(colours)) > 150
        hues = [_hue(colour) for colour in colours]
        assert all(
            later <= earlier for earlier, later in zip(hues, hues[1:], strict=False)
        )

    def test_a_count_the_function_cannot_answer_for_sits_at_the_cold_end(self) -> None:
        """A missing value becomes the coldest colour, never a crash in a repaint."""

        def holed(x: float) -> float:
            return 1.0 / (x - 5)

        assert heat_intensity(5, 10, holed) == 0.0
        assert heat_color(5, 10, holed) == heat_ramp_color(0.0)

    def test_a_cell_never_visited_takes_no_function_call_at_all(self) -> None:
        """No count means no colour, whichever ramp is being read.

        The check comes before the arithmetic, which is what keeps ``log(x)`` -- NaN at
        zero -- usable on a real canvas, where only visited cells are ever drawn.
        """

        def exploding(x: float) -> float:
            return 1.0 / 0

        assert heat_color(0, 10, exploding) == ""

    def test_a_function_with_no_span_over_the_run_leaves_every_cell_cold(self) -> None:
        """Nothing to divide by, so the map says nothing -- and does not guess.

        A constant range is a user asking the ramp to be one colour; inventing a scale
        for it would be the map disagreeing with the formula that was typed.
        """

        def constant(x: float) -> float:
            return 3.0

        assert all(
            heat_intensity(count, 100, constant) == 0.0 for count in (1, 2, 50, 100)
        )

    def test_a_decreasing_range_leaves_the_hottest_cell_hottest(self) -> None:
        """Anchoring is by count, not by size of the value.

        ``-x`` reverses the values and changes nothing about the map, which is the
        clearest statement of what a range function does: it moves the counts along the
        scale, it does not decide which of them deserves red.
        """

        def reversed_(x: float) -> float:
            return -x

        counts = range(1, 51)
        assert [heat_intensity(count, 50) for count in counts] == [
            heat_intensity(count, 50, reversed_) for count in counts
        ]

    def test_a_function_that_overshoots_its_own_ends_is_clamped(self) -> None:
        """A non-monotone formula cannot paint outside the ramp.

        ``x`` is a visit count, so an odd shape is legal to type, and the one promise
        the ramp keeps is that its colours stay on it.
        """

        def dips_below(x: float) -> float:
            return -200.0 if x == 5 else -(x**2)

        def spikes_above(x: float) -> float:
            return 50.0 if x == 5 else -(x**2)

        assert heat_intensity(5, 10, dips_below) == 1.0
        assert heat_intensity(5, 10, spikes_above) == 0.0
