"""Tests for ant movement and direction handling."""

from __future__ import annotations

import pytest

from model.ants import (
    ANT_TYPES,
    DELTAS,
    UP,
    ColorAntHead,
    NormalAntHead,
    StraightAntHead,
    UTurnAntHead,
    ant_type_for_name,
)
from model.rules import DOWN, LEFT, RIGHT, RULE_BY_SYMBOL


def test_deltas_match_screen_coordinates():
    """y grows downward in the view, so up is -y."""
    assert DELTAS[UP] == (0, -1)
    assert DELTAS[RIGHT] == (1, 0)
    assert DELTAS[DOWN] == (0, 1)
    assert DELTAS[LEFT] == (-1, 0)


def test_advance_moves_one_cell_per_direction():
    for direction, (dx, dy) in enumerate(DELTAS):
        ant = NormalAntHead(pos_x=5, pos_y=-3, direction=direction)
        ant.advance()
        assert ant.pos == (5 + dx, -3 + dy)


def test_turn_left_is_counter_clockwise():
    ant = NormalAntHead(pos_x=0, pos_y=0, direction=UP)
    ant.turn(RULE_BY_SYMBOL["L"].offset)
    assert ant.direction == LEFT


def test_turn_right_is_clockwise():
    ant = NormalAntHead(pos_x=0, pos_y=0, direction=UP)
    ant.turn(RULE_BY_SYMBOL["R"].offset)
    assert ant.direction == RIGHT


def test_uturn_then_straight():
    ant = NormalAntHead(pos_x=0, pos_y=0, direction=UP)
    ant.turn(RULE_BY_SYMBOL["U"].offset)
    assert ant.direction == DOWN
    ant.turn(RULE_BY_SYMBOL["S"].offset)
    assert ant.direction == DOWN


def test_four_lefts_return_to_start():
    ant = NormalAntHead(pos_x=0, pos_y=0, direction=UP)
    for _ in range(4):
        ant.turn(-1)
    assert ant.direction == UP


def test_direction_out_of_range_rejected():
    with pytest.raises(ValueError):
        NormalAntHead(pos_x=0, pos_y=0, direction=4)
    with pytest.raises(ValueError):
        NormalAntHead(pos_x=0, pos_y=0, direction=-1)


def test_start_defaults_to_placement():
    ant = NormalAntHead(pos_x=7, pos_y=-2)
    assert (ant.start_x, ant.start_y) == (7, -2)


def test_reset_to_start_restores_position_and_facing():
    ant = NormalAntHead(pos_x=7, pos_y=-2)
    ant.turn(RULE_BY_SYMBOL["R"].offset)
    ant.advance()
    ant.advance()
    assert ant.pos != (7, -2)
    ant.reset_to_start()
    assert ant.pos == (7, -2)
    assert ant.direction == UP


def test_copy_state_from_carries_identity():
    """Needed so switching ant type keeps placements and stats labels."""
    original = NormalAntHead(pos_x=3, pos_y=4)
    original.ant_id = 9
    original.label = "NormalAntHead #9"
    original.turn(RULE_BY_SYMBOL["L"].offset)
    original.advance()

    replacement = UTurnAntHead(pos_x=0, pos_y=0)
    replacement.copy_state_from(original)

    assert (replacement.pos_x, replacement.pos_y) == (original.pos_x, original.pos_y)
    assert replacement.direction == original.direction
    assert (replacement.start_x, replacement.start_y) == (3, 4)
    assert replacement.ant_id == 9
    assert replacement.label == "NormalAntHead #9"


def test_ant_type_lookup():
    assert ant_type_for_name("NormalAntHead") is NormalAntHead
    assert ant_type_for_name("ColorAntHead") is ColorAntHead
    assert ant_type_for_name("StraightAntHead") is StraightAntHead
    assert ant_type_for_name("UTurnAntHead") is UTurnAntHead
    with pytest.raises(KeyError):
        ant_type_for_name("Nope")


def test_every_ant_type_is_constructible_and_named():
    assert set(ANT_TYPES) == {
        "NormalAntHead", "ColorAntHead", "StraightAntHead", "UTurnAntHead",
    }
    for name, cls in ANT_TYPES.items():
        assert cls.__name__ == name
        assert cls(pos_x=0, pos_y=0) is not None


def test_ants_are_independent_objects():
    """Phase-through means no shared mutable state between ants."""
    a = ColorAntHead(pos_x=0, pos_y=0)
    b = ColorAntHead(pos_x=0, pos_y=0)
    a.advance()
    assert a.pos != b.pos
