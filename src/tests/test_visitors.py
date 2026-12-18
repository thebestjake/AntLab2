"""Tests for the Visitor pattern: dispatch, shared mechanics, incompatibility."""

from __future__ import annotations

import pytest

from model.ants import (
    UP,
    ColorAntHead,
    NormalAntHead,
    StraightAntHead,
    UTurnAntHead,
)
from model.rules import (
    GRAMMARS,
    RULE_BY_SYMBOL,
    IncompatibleAntTypeError,
)
from model.visitors import (
    VISITOR_TYPES,
    AntHeadVisitor,
    ColorAntHeadVisitor,
    NormalAntHeadVisitor,
    StraightAntHeadVisitor,
    UTurnAntHeadVisitor,
    visitor_type_for_name,
)
from model.world import World

LR = [RULE_BY_SYMBOL["L"], RULE_BY_SYMBOL["R"]]


def make_visitor(visitor_type, rules=None):
    world = World(rules if rules is not None else LR)
    return visitor_type(world), world


# ---- dispatch --------------------------------------------------------------
def test_each_visitor_handles_its_own_ant_type():
    pairs = [
        (NormalAntHeadVisitor, NormalAntHead),
        (ColorAntHeadVisitor, ColorAntHead),
        (StraightAntHeadVisitor, StraightAntHead),
        (UTurnAntHeadVisitor, UTurnAntHead),
    ]
    for visitor_type, ant_type in pairs:
        visitor, _ = make_visitor(visitor_type)
        ant = ant_type(pos_x=0, pos_y=0, direction=UP)
        rule = ant.accept(visitor)
        assert rule is RULE_BY_SYMBOL["L"]


def test_accept_returns_the_applied_rule():
    """A stepping ant lands on fresh state-0 cells, so the state-0 rule repeats.

    The world is checked directly for the state-1 case, since getting an ant
    back onto an already-touched cell takes several steps.
    """
    visitor, world = make_visitor(NormalAntHeadVisitor)
    ant = NormalAntHead(pos_x=0, pos_y=0)
    assert ant.accept(visitor) is RULE_BY_SYMBOL["L"]      # (0,0) was state 0
    assert ant.accept(visitor) is RULE_BY_SYMBOL["L"]      # (-1,0) is state 0

    cell = world.peek_cell(0, 0)
    assert cell.state == 1
    assert world.rule_for_state(cell.state) is RULE_BY_SYMBOL["R"]


def test_all_four_visit_methods_exist_on_base():
    """The whole visitor interface is implemented on the base class."""
    for method in (
        "visit_NormalAntHead", "visit_ColorAntHead",
        "visit_StraightAntHead", "visit_UTurnAntHead",
    ):
        assert hasattr(AntHeadVisitor, method)


def test_visitor_cannot_be_instantiated_directly():
    """ABC: the base class is abstract via ANT_TYPE being unset + abstract pass."""
    with pytest.raises(TypeError):
        AntHeadVisitor(World(LR))


# ---- the runtime validator (12 invalid combinations) ----------------------
VISITORS = [
    NormalAntHeadVisitor, ColorAntHeadVisitor,
    StraightAntHeadVisitor, UTurnAntHeadVisitor,
]
ANTS = [NormalAntHead, ColorAntHead, StraightAntHead, UTurnAntHead]


def test_every_mismatched_pair_raises():
    """4 visitors x 4 ant types, minus the 4 valid ones = 12 raises."""
    checked = 0
    for visitor_type in VISITORS:
        visitor, _ = make_visitor(visitor_type)
        for ant_type in ANTS:
            if ant_type is visitor_type.ANT_TYPE:
                continue
            ant = ant_type(pos_x=0, pos_y=0)
            with pytest.raises(IncompatibleAntTypeError) as exc:
                ant.accept(visitor)
            assert visitor_type.__name__ in str(exc.value)
            assert ant_type.__name__ in str(exc.value)
            checked += 1
    assert checked == 12


def test_mismatched_pair_leaves_world_untouched():
    visitor, world = make_visitor(NormalAntHeadVisitor)
    ant = StraightAntHead(pos_x=0, pos_y=0)
    with pytest.raises(IncompatibleAntTypeError):
        ant.accept(visitor)
    assert world.touched_count == 0
    assert ant.pos == (0, 0)
    assert ant.direction == UP


def test_error_is_a_type_error():
    visitor, _ = make_visitor(UTurnAntHeadVisitor)
    with pytest.raises(TypeError):
        NormalAntHead(pos_x=0, pos_y=0).accept(visitor)


# ---- shared mechanics ----------------------------------------------------
def test_step_order_is_read_turn_move():
    """Rule comes from the pre-increment state; the ant moves after turning."""
    visitor, world = make_visitor(NormalAntHeadVisitor)
    ant = NormalAntHead(pos_x=0, pos_y=0, direction=UP)

    ant.accept(visitor)      # state 0 -> L -> face left -> move
    assert ant.pos == (-1, 0)
    assert world.get_cell(0, 0).state == 1

    ant.accept(visitor)      # (0,0) state 0 -> L -> face down -> move
    assert ant.pos == (-1, 1)


def test_state_increment_happens_once_per_step():
    visitor, world = make_visitor(NormalAntHeadVisitor)
    ant = NormalAntHead(pos_x=0, pos_y=0)
    ant.accept(visitor)
    assert world.peek_cell(0, 0).visit_count == 1
    ant.accept(visitor)      # ant left; a new cell was created instead
    assert world.peek_cell(0, 0).visit_count == 1
    assert world.peek_cell(-1, 0).visit_count == 1


def test_visitor_holds_no_own_ruleset():
    """Design decision: rules live only on World, by reference."""
    visitor, world = make_visitor(NormalAntHeadVisitor, [RULE_BY_SYMBOL[s] for s in "LRS"])
    assert not hasattr(visitor, "rules")
    assert visitor.world is world
    assert world.state_count == 3


def test_visitor_sees_world_rule_changes_without_rebuilding():
    """No Rule copies on the visitor, so a swapped ruleset applies at once."""
    visitor, world = make_visitor(NormalAntHeadVisitor)
    ant = NormalAntHead(pos_x=0, pos_y=0, direction=UP)
    assert ant.accept(visitor) is RULE_BY_SYMBOL["L"]      # state 0 of "LR"

    world.set_rules([RULE_BY_SYMBOL["R"], RULE_BY_SYMBOL["L"]])
    # The ant has stepped onto a fresh state-0 cell, so state 0 now means R.
    assert ant.accept(visitor) is RULE_BY_SYMBOL["R"]


def test_grammar_matches_the_grammar_table():
    for visitor_type in VISITORS:
        assert visitor_type.grammar() is GRAMMARS[visitor_type.__name__]


def test_visitor_ant_type_matches_grammar_symbols():
    """Sanity: 2-symbol grammar for normal, and ANT_TYPE naming stays aligned."""
    assert NormalAntHeadVisitor.ANT_TYPE is NormalAntHead
    assert GRAMMARS["NormalAntHeadVisitor"].max_len == 2


def test_describe_cell_does_not_create_a_cell():
    visitor, world = make_visitor(NormalAntHeadVisitor)
    cell = visitor.describe_cell(3, 3)
    assert (cell.pos_x, cell.pos_y, cell.state) == (3, 3, 0)
    assert world.touched_count == 0


# ---- registry ------------------------------------------------------------
def test_visitor_lookup():
    assert visitor_type_for_name("NormalAntHeadVisitor") is NormalAntHeadVisitor
    assert visitor_type_for_name("UTurnAntHeadVisitor") is UTurnAntHeadVisitor
    with pytest.raises(KeyError):
        visitor_type_for_name("Nope")


def test_registries_are_consistent():
    """Every visitor name has a grammar, a default rule string, and an ANT_TYPE."""
    from model.ants import ANT_TYPES
    from model.rules import DEFAULT_RULE_STRINGS

    assert set(VISITOR_TYPES) == set(GRAMMARS) == set(DEFAULT_RULE_STRINGS)
    for _name, visitor_type in VISITOR_TYPES.items():
        assert visitor_type.ANT_TYPE.__name__ in ANT_TYPES


# ---- the stay rule (N) ----------------------------------------------------
NNN = [RULE_BY_SYMBOL[symbol] for symbol in "NNN"]

STAY_PAIRS = [
    (ColorAntHeadVisitor, ColorAntHead),
    (StraightAntHeadVisitor, StraightAntHead),
    (UTurnAntHeadVisitor, UTurnAntHead),
]


@pytest.mark.parametrize("visitor_type,ant_type", STAY_PAIRS)
def test_stay_increments_the_cell_without_moving_the_ant(visitor_type, ant_type):
    """Position and heading both survive an N step.

    The heading matters as much as the position here: N's offset is 0 like S's,
    so a visitor keyed on the offset would pass the position half by accident.
    """
    visitor, world = make_visitor(visitor_type, NNN)
    ant = ant_type(pos_x=0, pos_y=0, direction=UP)

    rule = ant.accept(visitor)

    assert rule is RULE_BY_SYMBOL["N"]
    assert ant.pos == (0, 0)
    assert ant.direction == UP
    assert world.peek_cell(0, 0).state == 1
    assert world.touched_count == 1


@pytest.mark.parametrize("visitor_type,ant_type", STAY_PAIRS)
def test_stay_walks_one_cell_through_every_state(visitor_type, ant_type):
    """Three N states cycle 0->1->2->0 while the ant never leaves home."""
    visitor, world = make_visitor(visitor_type, NNN)
    ant = ant_type(pos_x=0, pos_y=0, direction=UP)

    for expected_state in (1, 2, 0):
        ant.accept(visitor)
        assert ant.pos == (0, 0)
        assert world.peek_cell(0, 0).state == expected_state

    assert world.touched_count == 1
    assert world.painted_count == 0


def test_straight_moves_where_stay_does_not():
    """The distinction N makes necessary: same offset, opposite behaviour.

    Ruleset "NS" so both steps happen on the *same* cell: state 0 is N, state 1
    is S. Both have offset 0, so if the visitor keyed on the offset the second
    half of this test would pass for the wrong reason.
    """
    rules = [RULE_BY_SYMBOL["N"], RULE_BY_SYMBOL["S"]]
    visitor, _ = make_visitor(StraightAntHeadVisitor, rules)
    ant = StraightAntHead(pos_x=0, pos_y=0, direction=UP)

    ant.accept(visitor)                       # state 0 -> N: stay put
    assert ant.pos == (0, 0)
    assert ant.direction == UP

    ant.accept(visitor)                       # state 1 -> S: same heading, step on
    assert ant.pos == (0, -1)
    assert ant.direction == UP

