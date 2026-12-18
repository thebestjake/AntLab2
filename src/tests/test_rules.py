"""Tests for the rule registry, grammars, and direction maths. Qt-free."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from model.rules import (
    DEFAULT_RULE_STRINGS,
    DIRECTION_COUNT,
    GRAMMARS,
    RULE_BY_SYMBOL,
    IncompatibleAntTypeError,
    RuleError,
    RuleLookupError,
)


def test_rule_offsets_match_design():
    assert RULE_BY_SYMBOL["L"].offset == -1
    assert RULE_BY_SYMBOL["R"].offset == 1
    assert RULE_BY_SYMBOL["S"].offset == 0
    assert RULE_BY_SYMBOL["U"].offset == 2


def test_apply_wraps_in_both_directions():
    up, right, down, left = 0, 1, 2, 3
    L = RULE_BY_SYMBOL["L"]
    R = RULE_BY_SYMBOL["R"]
    U = RULE_BY_SYMBOL["U"]
    S = RULE_BY_SYMBOL["S"]

    assert S.apply(up) == up
    assert R.apply(right) == down
    assert L.apply(up) == left
    assert L.apply(left) == down
    assert U.apply(up) == down
    assert U.apply(down) == up
    # Two lefts equal a u-turn.
    assert L.apply(L.apply(up)) == U.apply(up)


def test_apply_never_leaves_direction_range():
    for rule in RULE_BY_SYMBOL.values():
        for direction in range(DIRECTION_COUNT):
            assert 0 <= rule.apply(direction) < DIRECTION_COUNT


def test_rules_are_shared_singleton_objects():
    """Exactly five Rule objects exist; the ruleset holds references."""
    from model.world import World

    world = World([RULE_BY_SYMBOL["L"], RULE_BY_SYMBOL["R"]])
    assert world.rules[0] is RULE_BY_SYMBOL["L"]
    assert world.rules[1] is RULE_BY_SYMBOL["R"]


def test_rules_are_frozen():
    """The shared Rule objects are immutable, so no call site can bend one."""
    rule = RULE_BY_SYMBOL["L"]
    with pytest.raises(FrozenInstanceError):
        rule.offset = 5


def test_grammars_cover_every_default_rule_string():
    for visitor_name, default in DEFAULT_RULE_STRINGS.items():
        grammar = GRAMMARS[visitor_name]
        assert len(default) >= grammar.min_len
        assert set(default) <= grammar.symbol_set


def test_grammar_describe_helpers():
    grammar = GRAMMARS["NormalAntHeadVisitor"]
    assert grammar.describe_symbols() == "L R"
    assert grammar.describe_length() == "exactly 2 rules"
    assert GRAMMARS["ColorAntHeadVisitor"].describe_length() == "2 or more rules"


def test_exception_hierarchy():
    """RuleError is a ValueError, IncompatibleAntTypeError a TypeError."""
    assert issubclass(RuleError, ValueError)
    assert issubclass(IncompatibleAntTypeError, TypeError)
    assert issubclass(RuleLookupError, KeyError)


# ---- the stay rule (N) -----------------------------------------------------
def test_stay_rule_shares_Ss_offset_but_does_not_move():
    """``offset`` alone cannot separate S from N: both are zero.

    ``moves`` is the field that carries the difference, which is why it exists
    rather than a special case in the visitor keyed on the symbol.
    """
    assert RULE_BY_SYMBOL["N"].offset == 0
    assert RULE_BY_SYMBOL["N"].moves is False
    for symbol in "LRSU":
        assert RULE_BY_SYMBOL[symbol].moves is True


def test_stay_rule_leaves_the_heading_untouched():
    stay = RULE_BY_SYMBOL["N"]
    for direction in range(DIRECTION_COUNT):
        assert stay.apply(direction) == direction


def test_stay_is_in_every_grammar_but_the_normal_ants():
    """Langton's ant is the one ant type N does not apply to."""
    assert "N" not in GRAMMARS["NormalAntHeadVisitor"].symbol_set
    for visitor_name in ("ColorAntHeadVisitor", "StraightAntHeadVisitor", "UTurnAntHeadVisitor"):
        assert "N" in GRAMMARS[visitor_name].symbol_set


def test_widened_grammars_describe_stay_last():
    """The hint text prints this order, so appending N keeps L R S U stable."""
    assert GRAMMARS["ColorAntHeadVisitor"].describe_symbols() == "L R N"
    assert GRAMMARS["StraightAntHeadVisitor"].describe_symbols() == "L R S N"
    assert GRAMMARS["UTurnAntHeadVisitor"].describe_symbols() == "L R S U N"


def test_defaults_stay_free_of_stay():
    """No ant type starts on a rule that pins it to one cell."""
    for default in DEFAULT_RULE_STRINGS.values():
        assert "N" not in default

