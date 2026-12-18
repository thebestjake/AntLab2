"""The swatch key: one small type whose whole job is not colliding.

Kept Qt-free and in ``utility`` so the mapping is testable without a display, the
same reasoning as ``utility.hsv_wheel``. These tests are short because the type has
almost no behaviour -- what they pin is the two things that would be expensive to
get wrong: that the three kinds stay distinct in a dict, and that the wording every
status line and picker title comes from is one wording rather than three.
"""

from __future__ import annotations

import pytest

from utility.color_keys import ANT, BLANK, STATE, ColorKey


class TestIdentity:
    def test_the_three_kinds_do_not_collide(self) -> None:
        """Every "zero" is a different colour slot.

        The legend has a row for state 0 (the canvas), a row for state 1, and a row
        for the first ant head. All three can be described as zero or one by some
        numbering, and a dict that merged them would park a picker on the wrong row.
        """
        keys = {
            ColorKey.state(0): "state 0",
            ColorKey.blank(): "blank",
            ColorKey.ant(0): "ant 0",
            ColorKey.state(1): "state 1",
            ColorKey.ant(1): "ant 1",
        }
        assert len(keys) == 5

    def test_equal_keys_are_equal_and_hashable(self) -> None:
        assert ColorKey.ant(2) == ColorKey.ant(2)
        assert ColorKey.ant(2) != ColorKey.ant(3)
        assert ColorKey.state(2) != ColorKey.ant(2)
        assert len({ColorKey.blank(), ColorKey.blank()}) == 1

    @pytest.mark.parametrize(
        "key,kind",
        [
            (ColorKey.state(1), STATE),
            (ColorKey.blank(), BLANK),
            (ColorKey.ant(0), ANT),
        ],
    )
    def test_each_constructor_names_its_kind(self, key: ColorKey, kind: str) -> None:
        assert key.kind == kind


class TestQuestions:
    @pytest.mark.parametrize(
        "key,state,blank,ant",
        [
            (ColorKey.state(3), True, False, False),
            (ColorKey.blank(), False, True, False),
            (ColorKey.ant(3), False, False, True),
        ],
    )
    def test_exactly_one_kind_is_true(
        self, key: ColorKey, state: bool, blank: bool, ant: bool
    ) -> None:
        assert key.is_state is state
        assert key.is_blank is blank
        assert key.is_ant is ant


class TestWording:
    """One home for the wording, so the picker title and the status bar cannot
    describe the same row two different ways."""

    def test_describe_reads_as_a_noun_phrase(self) -> None:
        assert ColorKey.state(2).describe() == "state 2"
        assert ColorKey.blank().describe() == "blank cells (the canvas)"
        assert ColorKey.ant(0).describe() == "ant head 0"

    def test_an_unknown_kind_says_so_rather_than_raising(self) -> None:
        """A hand-built key should report itself, not crash a status line."""
        assert "mystery" in ColorKey("mystery", 4).describe()

    def test_the_blank_row_is_not_called_a_state(self) -> None:
        """The wording is the user's model of the panel.

        "state 0" on its own reads like another cell colour you could paint, which
        is precisely the confusion the separate kind exists to avoid.
        """
        described = ColorKey.blank().describe()
        assert "canvas" in described
        assert not described.startswith("state")
