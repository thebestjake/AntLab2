"""The picker's geometry and colour maths, with no Qt anywhere.

``view/color_picker.py`` is a skin over these functions: it paints where
``layout_for`` says and reads a colour with the two hit-tests. So every claim
that could go wrong -- a hue read from the wrong side of the wheel, a square
that does not fit inside the ring, a hex string that drifts on a round trip --
is checkable here, headless, in microseconds.

The hue convention under test is the one documented in ``utility.hsv_wheel``:
degrees measured clockwise on screen from 3 o'clock.
"""

from __future__ import annotations

import math

import pytest

from utility.hsv_wheel import (
    hex_to_hsv,
    hsv_to_hex,
    layout_for,
    normalize_hex,
    ring_hit_test,
    sv_hit_test,
)

#: The layout every geometry test below reads from, so the pixel offsets in the
#: hit-test cases are obvious: center (100, 100), ring from r=86 to r=99.
SIZE = 200


class TestHexAndHsv:
    def test_the_pure_hues_convert_to_the_obvious_hsv(self) -> None:
        assert hex_to_hsv("#ff0000") == (0.0, 1.0, 1.0)
        assert hex_to_hsv("#00ff00") == pytest.approx((1 / 3, 1.0, 1.0))
        assert hex_to_hsv("#0000ff") == pytest.approx((2 / 3, 1.0, 1.0))

    def test_black_white_and_grey_have_no_saturation(self) -> None:
        assert hex_to_hsv("#000000") == (0.0, 0.0, 0.0)
        assert hex_to_hsv("#ffffff") == (0.0, 0.0, 1.0)
        _hue, saturation, value = hex_to_hsv("#808080")
        assert saturation == 0.0
        assert value == pytest.approx(0x80 / 255.0)

    @pytest.mark.parametrize(
        "hex_color",
        [
            "#ffffff",
            "#000000",
            "#ff0000",
            "#ff8000",
            "#80ff80",
            "#123456",
            "#0a0b0c",
        ],
    )
    def test_a_hex_string_survives_a_hsv_round_trip(self, hex_color: str) -> None:
        """The picker reads a colour as HSV and writes it back as hex.

        If the round trip moved the hex, picking a colour twice in a row would
        walk it away from what the user chose.
        """
        assert hsv_to_hex(*hex_to_hsv(hex_color)) == hex_color

    def test_a_hex_string_without_its_hash_or_in_upper_case_is_accepted(self) -> None:
        assert hex_to_hsv("FF8000") == hex_to_hsv("#ff8000")

    @pytest.mark.parametrize("bad", ["", "#ff", "#gggggg", "not a colour", "#ffffff00"])
    def test_a_malformed_hex_string_is_rejected_not_guessed(self, bad: str) -> None:
        with pytest.raises(ValueError):
            normalize_hex(bad)

    def test_the_hue_wraps_so_360_degrees_is_red_again(self) -> None:
        assert hsv_to_hex(1.0, 1.0, 1.0) == "#ff0000"
        assert hsv_to_hex(360.0 / 360.0, 1.0, 1.0) == "#ff0000"

    def test_out_of_range_components_clamp_instead_of_raising(self) -> None:
        """They arrive from dragging past an edge, so clamping is the friendly answer."""
        assert hsv_to_hex(0.0, 1.0, 2.0) == "#ff0000"
        assert hsv_to_hex(0.0, -1.0, 1.0) == "#ffffff"


class TestLayout:
    def test_the_square_is_inscribed_in_the_ring(self) -> None:
        """The square's corners touch the ring's inner edge -- no dead ring of
        space between the two controls, and no corner cut off the square."""
        layout = layout_for(SIZE)
        half = layout.square_side / 2.0
        corner_distance = math.hypot(half, half)
        assert corner_distance == pytest.approx(layout.inner_radius)

    def test_the_square_is_centered_on_the_ring(self) -> None:
        layout = layout_for(SIZE)
        assert layout.square_left + layout.square_side / 2 == pytest.approx(layout.center_x)
        assert layout.square_top + layout.square_side / 2 == pytest.approx(layout.center_y)

    def test_the_ring_has_a_real_thickness(self) -> None:
        layout = layout_for(SIZE)
        assert layout.outer_radius > layout.inner_radius > 0

    def test_everything_grows_with_the_widget(self) -> None:
        small, big = layout_for(120), layout_for(240)
        assert big.outer_radius > small.outer_radius
        assert big.square_side > small.square_side


class TestRingHitTest:
    def test_the_three_oclock_position_reads_hue_zero(self) -> None:
        layout = layout_for(SIZE)
        point = layout.center_x + (layout.inner_radius + layout.outer_radius) / 2
        assert ring_hit_test(point, layout.center_y, layout) == pytest.approx(0.0, abs=1e-6)

    @pytest.mark.parametrize(
        ("dx", "dy", "expected"),
        [(1.0, 0.0, 0.0), (0.0, 1.0, 90.0), (-1.0, 0.0, 180.0), (0.0, -1.0, 270.0)],
    )
    def test_the_hue_grows_clockwise_around_the_ring(
        self, dx: float, dy: float, expected: float
    ) -> None:
        """The four cardinal points, read back from known offsets.

        This is the assertion that keeps the painter and the hit-test pointing
        the same way: a flipped sign here means the wheel paints its colours in
        the order the finger cannot find them in.
        """
        layout = layout_for(SIZE)
        radius = (layout.inner_radius + layout.outer_radius) / 2
        hue = ring_hit_test(layout.center_x + dx * radius, layout.center_y + dy * radius, layout)
        assert hue == pytest.approx(expected, abs=1e-6)

    def test_the_hole_reads_no_hue(self) -> None:
        """The middle belongs to the SV square; a press there is not a hue pick."""
        layout = layout_for(SIZE)
        assert ring_hit_test(layout.center_x, layout.center_y, layout) is None

    def test_outside_the_wheel_reads_no_hue(self) -> None:
        layout = layout_for(SIZE)
        beyond = layout.center_x + layout.outer_radius + 1
        assert ring_hit_test(beyond, layout.center_y, layout) is None
        assert ring_hit_test(0, 0, layout) is None

    def test_the_ring_includes_both_of_its_edges(self) -> None:
        """Just inside each radius is still a hue pick.

        Not tested at the exact radius: `hypot` is not exact, so a point built as
        `center + inner_radius` can land a float below `inner_radius` and read as
        the hole. An inset of a thousandth of a pixel is what "the edge counts"
        means in practice, and it is far below anything a mouse can aim at.
        """
        layout = layout_for(SIZE)
        for radius in (layout.inner_radius + 1e-3, layout.outer_radius - 1e-3):
            assert ring_hit_test(layout.center_x + radius, layout.center_y, layout) is not None


class TestSvHitTest:
    def test_the_center_of_the_square_is_half_saturated_and_half_bright(self) -> None:
        layout = layout_for(SIZE)
        assert sv_hit_test(layout.center_x, layout.center_y, layout) == pytest.approx((0.5, 0.5))

    def test_saturations_grows_right_and_value_grows_up(self) -> None:
        layout = layout_for(SIZE)
        center = layout.center_y
        assert sv_hit_test(layout.square_right, center, layout)[0] == pytest.approx(1.0)
        assert sv_hit_test(layout.square_left, center, layout)[0] == pytest.approx(0.0)
        assert sv_hit_test(layout.center_x, layout.square_top, layout)[1] == pytest.approx(1.0)
        assert sv_hit_test(layout.center_x, layout.square_bottom, layout)[1] == pytest.approx(0.0)

    def test_a_press_past_the_edge_clamps_to_that_edge(self) -> None:
        """Dead zones at the edge of a 200px control would be maddening to hit."""
        layout = layout_for(SIZE)
        saturation, value = sv_hit_test(layout.square_right + 4, layout.center_y, layout)
        assert saturation == 1.0
        assert value == pytest.approx(0.5)
        saturation, value = sv_hit_test(layout.center_x, layout.square_top - 4, layout)
        assert value == 1.0
        assert saturation == pytest.approx(0.5)

    def test_a_press_on_the_ring_reads_no_sv(self) -> None:
        layout = layout_for(SIZE)
        radius = (layout.inner_radius + layout.outer_radius) / 2
        assert sv_hit_test(layout.center_x + radius, layout.center_y, layout) is None

    def test_the_ring_and_the_square_never_both_claim_a_press(self) -> None:
        """The widget asks one question at a time; overlapping answers would make
        a single pixel either a hue change or a saturation change at random."""
        layout = layout_for(SIZE)
        for step in range(0, SIZE, 7):
            for other in range(0, SIZE, 7):
                on_ring = ring_hit_test(step, other, layout) is not None
                on_square = sv_hit_test(step, other, layout) is not None
                assert not (on_ring and on_square)
