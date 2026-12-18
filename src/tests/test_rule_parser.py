"""Tests for rule string parsing and the per-ant-type grammars."""

from __future__ import annotations

import pytest

from model.rule_parser import (
    grammar_for,
    is_valid_rule_string,
    normalize,
    parse_rule_string,
    rule_name_for,
    rules_to_string,
)
from model.rules import (
    DEFAULT_RULE_STRINGS,
    GRAMMARS,
    RULE_BY_SYMBOL,
    RuleError,
)

NORMAL = "NormalAntHeadVisitor"
COLOR = "ColorAntHeadVisitor"
STRAIGHT = "StraightAntHeadVisitor"
UTURN = "UTurnAntHeadVisitor"


# ---- happy paths -----------------------------------------------------------
@pytest.mark.parametrize("text", ["LR", "RL", "LL", "RR"])
def test_normal_ant_accepts_lr_pairs(text):
    rules = parse_rule_string(text, NORMAL)
    assert [r.symbol for r in rules] == list(text)


def test_ruleset_index_equals_cell_state():
    """ruleset[state] is the rule for that state -- the core indexing contract."""
    rules = parse_rule_string("RLL", COLOR)
    assert rules[0] is RULE_BY_SYMBOL["R"]
    assert rules[1] is RULE_BY_SYMBOL["L"]
    assert rules[2] is RULE_BY_SYMBOL["L"]


def test_color_ant_accepts_long_rule_strings():
    """Unbounded states: a long rule string must parse and set state_count."""
    text = "LR" * 32
    rules = parse_rule_string(text, COLOR)
    assert len(rules) == 64


def test_straight_ant_accepts_any_length():
    """Decision: straight ants allow any length, no power-of-two requirement."""
    for text in ["LS", "LRS", "LRSRS", "SSSSSSSS", "LRLRSLRSLRS"]:
        assert len(parse_rule_string(text, STRAIGHT)) == len(text)


def test_uturn_ant_accepts_all_four_symbols():
    rules = parse_rule_string("LRSULRSU", UTURN)
    assert [r.symbol for r in rules] == list("LRSULRSU")


def test_all_defaults_parse_for_their_own_type():
    for visitor_name, default in DEFAULT_RULE_STRINGS.items():
        rules = parse_rule_string(default, visitor_name)
        assert len(rules) == len(default)


# ---- rejection: wrong symbol ----------------------------------------------
def test_normal_ant_rejects_straight():
    with pytest.raises(RuleError) as exc:
        parse_rule_string("LS", NORMAL)
    assert "S" in str(exc.value)
    assert "L R" in str(exc.value)


def test_color_ant_rejects_uturn():
    """A u-turn rule cannot be put on the Color ant - that is a grammar rule."""
    with pytest.raises(RuleError) as exc:
        parse_rule_string("LRU", COLOR)
    assert "U" in str(exc.value)


def test_color_ant_rejects_straight():
    with pytest.raises(RuleError):
        parse_rule_string("LRS", COLOR)


def test_straight_ant_rejects_uturn():
    with pytest.raises(RuleError):
        parse_rule_string("LRSU", STRAIGHT)


def test_arbitrary_text_is_rejected():
    for text in ["hello", ";;", "123", "LR;", "!LR"]:
        with pytest.raises(RuleError):
            parse_rule_string(text, COLOR)


@pytest.mark.parametrize("text", ["lr", "Lr", "lR", "LR"])
def test_case_never_changes_the_ruleset(text):
    """Symbols are case-insensitive: the box need not be typed upper case."""
    rules = parse_rule_string(text, NORMAL)
    assert [r.symbol for r in rules] == ["L", "R"]


def test_lowercase_folds_to_the_shared_rule_singletons():
    """Folding happens before the lookup, so the four Rule instances stay unique."""
    rules = parse_rule_string("lr", COLOR)
    assert rules[0] is RULE_BY_SYMBOL["L"]
    assert rules[1] is RULE_BY_SYMBOL["R"]


def test_mixed_case_accepts_all_four_symbols():
    rules = parse_rule_string("lRsU", UTURN)
    assert [r.symbol for r in rules] == list("LRSU")


def test_lowercase_input_renders_back_uppercase():
    """Canonical form is what the rule box and presets show afterwards."""
    assert rules_to_string(parse_rule_string("lrsu", UTURN)) == "LRSU"


@pytest.mark.parametrize(
    "text,visitor_name",
    [
        ("ls", NORMAL),
        ("lru", COLOR),
        ("lrs", COLOR),
        ("lrsu", STRAIGHT),
        ("lx", COLOR),
    ],
)
def test_lowercase_does_not_smuggle_in_a_forbidden_symbol(text, visitor_name):
    """Case folding widens spelling only, never what a grammar accepts."""
    with pytest.raises(RuleError):
        parse_rule_string(text, visitor_name)


def test_lowercase_rejection_names_the_symbol_canonically():
    with pytest.raises(RuleError) as exc:
        parse_rule_string("lru", COLOR)
    assert "'U'" in str(exc.value)


def test_rejection_message_lists_every_bad_symbol_once():
    with pytest.raises(RuleError) as exc:
        parse_rule_string("LRSUXU", COLOR)
    message = str(exc.value)
    assert "'SUX'" in message          # sorted and deduplicated


# ---- rejection: length ----------------------------------------------------
def test_normal_ant_requires_exactly_two():
    with pytest.raises(RuleError):
        parse_rule_string("L", NORMAL)
    with pytest.raises(RuleError):
        parse_rule_string("LRL", NORMAL)


def test_minimum_length_is_two_elsewhere():
    for visitor_name in (COLOR, STRAIGHT, UTURN):
        with pytest.raises(RuleError):
            parse_rule_string("L", visitor_name)


def test_empty_and_whitespace_only_are_rejected():
    for visitor_name in GRAMMARS:
        for text in ["", "   ", "\n", "\t \n"]:
            with pytest.raises(RuleError):
                parse_rule_string(text, visitor_name)


def test_normal_ant_has_no_extra_length_room():
    """Normal ant's max_len is 2; the other three are unbounded."""
    assert GRAMMARS[NORMAL].max_len == 2
    for visitor_name in (COLOR, STRAIGHT, UTURN):
        assert GRAMMARS[visitor_name].max_len is None


# ---- whitespace tolerance -------------------------------------------------
@pytest.mark.parametrize("text", ["L R", "LR\n", " L\tR ", "L\nR\n", "  LR  "])
def test_whitespace_is_insignificant(text):
    """A wrapped rule box produces newlines; they must not be errors."""
    assert [r.symbol for r in parse_rule_string(text, NORMAL)] == ["L", "R"]


def test_whitespace_only_after_strip_is_empty():
    assert normalize("\n \t ") == ""
    with pytest.raises(RuleError):
        parse_rule_string("\n \t ", NORMAL)


# ---- unknown ant type -----------------------------------------------------
def test_unknown_visitor_raises_key_error():
    with pytest.raises(KeyError):
        parse_rule_string("LR", "NotAVisitor")
    with pytest.raises(KeyError):
        grammar_for("NotAVisitor")


def test_unknown_visitor_error_lists_known_types():
    with pytest.raises(KeyError) as exc:
        grammar_for("Nope")
    assert NORMAL in str(exc.value)


# ---- helpers --------------------------------------------------------------
def test_round_trip_rules_to_string():
    for visitor_name, default in DEFAULT_RULE_STRINGS.items():
        rules = parse_rule_string(default, visitor_name)
        assert rules_to_string(rules) == default


def test_is_valid_predicate_agrees_with_parser():
    cases = [
        ("LR", NORMAL, True),
        ("lr", NORMAL, True),
        ("Lr S", STRAIGHT, True),
        ("LRL", NORMAL, False),
        ("LRS", COLOR, False),
        ("lrs", COLOR, False),
        ("LRS", STRAIGHT, True),
        ("LRN", COLOR, True),
        ("lrn", UTURN, True),
        ("LRN", NORMAL, False),
        ("", COLOR, False),
        ("LR", "Nope", False),
    ]
    for text, visitor_name, expected in cases:
        assert is_valid_rule_string(text, visitor_name) is expected


def test_grammar_for_returns_the_table_entry():
    assert grammar_for(NORMAL) is GRAMMARS[NORMAL]


# ---- the stay rule (N) ----------------------------------------------------
@pytest.mark.parametrize("text", ["LN", "NL", "NN", "LRN", "LLN", "LRNN"])
def test_stay_parses_for_every_type_but_the_normal_ant(text):
    for visitor_name in (COLOR, STRAIGHT, UTURN):
        rules = parse_rule_string(text, visitor_name)
        assert [r.symbol for r in rules] == list(text)


def test_normal_ant_rejects_stay():
    """The grammar, not the visitor, is what excludes N from Langton's ant."""
    with pytest.raises(RuleError) as exc:
        parse_rule_string("LRN", NORMAL)
    assert "'N'" in str(exc.value)
    assert "allowed: L R" in str(exc.value)


def test_stay_is_length_checked_like_any_other_symbol():
    for visitor_name in (COLOR, STRAIGHT, UTURN):
        with pytest.raises(RuleError):
            parse_rule_string("N", visitor_name)


def test_lowercase_stay_folds_and_renders_upper():
    assert rules_to_string(parse_rule_string("lrn", COLOR)) == "LRN"
    assert parse_rule_string("ln", COLOR)[1] is RULE_BY_SYMBOL["N"]


def test_lowercase_n_does_not_smuggle_into_the_normal_ant():
    with pytest.raises(RuleError):
        parse_rule_string("lrn", NORMAL)


# ---- the macro grammar, seen through this parser ---------------------------
# The expander itself is tested in tests/test_rule_macro.py. What belongs here
# is the seam: the grammar checks the *expansion*, so a macro rule string is
# judged by exactly the same rules as the flat string it stands for.
@pytest.mark.parametrize(
    "text,expected",
    [
        ("(RL)", "RL"),
        ("(RL)3", "RLRLRL"),
        ("R5L", "RRRRRL"),
        ("((RR)2L)2", "RRRRLRRRRL"),
    ],
)
def test_macro_rule_strings_parse_to_the_flat_ruleset(text, expected):
    rules = parse_rule_string(text, COLOR)
    assert [r.symbol for r in rules] == list(expected)


def test_a_macro_and_the_flat_string_it_expands_to_are_one_ruleset():
    """Identical Rule objects: the macro form is sugar, not a second machine."""
    assert parse_rule_string("((RR)2L)2", COLOR) == parse_rule_string(
        "RRRRLRRRRL", COLOR
    )


def test_the_ruleset_from_a_macro_string_is_indexed_by_state():
    rules = parse_rule_string("(RL)3", COLOR)
    assert len(rules) == 6
    assert rules[0] is RULE_BY_SYMBOL["R"]
    assert rules[5] is RULE_BY_SYMBOL["L"]


def test_a_macro_string_is_still_length_checked_for_the_normal_ant():
    """``(RL)3`` is six states, and NormalAnt takes exactly two -- parenthesised
    or not, the length rule is about the expansion."""
    with pytest.raises(RuleError) as exc:
        parse_rule_string("(RL)3", NORMAL)
    assert "got 6" in str(exc.value)
    assert "(RL)3 expands to RLRLRL" in str(exc.value)


def test_a_rejection_of_a_flat_string_does_not_quote_an_expansion():
    with pytest.raises(RuleError) as exc:
        parse_rule_string("LRL", NORMAL)
    assert "expands to" not in str(exc.value)


def test_a_forbidden_symbol_inside_a_group_is_still_rejected_by_the_grammar():
    """The expander is grammar-blind, so U in a group is U out of one."""
    with pytest.raises(RuleError) as exc:
        parse_rule_string("(LRU)", COLOR)
    assert "'U'" in str(exc.value)
    assert "allowed: L R N" in str(exc.value)


def test_bad_symbols_are_reported_once_however_many_copies_a_count_makes():
    with pytest.raises(RuleError) as exc:
        parse_rule_string("(LXU)4", COLOR)
    assert "'UX'" in str(exc.value)


def test_macro_syntax_errors_reach_the_caller_as_rule_errors():
    """One exception type for "this string is not a rule string"."""
    for text in ["(RL", "RL)", "()", "R0", "2R", "R1001"]:
        with pytest.raises(RuleError):
            parse_rule_string(text, COLOR)


def test_the_expansion_cap_is_enforced_through_the_parser():
    with pytest.raises(RuleError) as exc:
        parse_rule_string("((((R9)9)9)9)", COLOR)
    assert "1000" in str(exc.value)


def test_lowercase_macro_strings_render_back_uppercase():
    assert rules_to_string(parse_rule_string("(rl)3", COLOR)) == "RLRLRL"


@pytest.mark.parametrize(
    "text,visitor_name,expected",
    [
        ("(RL)2", COLOR, True),
        ("(lr)", NORMAL, True),
        ("(rl)2", NORMAL, False),
        ("(RL)3", NORMAL, False),
        ("(LRU)", COLOR, False),
        ("(RL", COLOR, False),
        ("R0L", COLOR, False),
    ],
)
def test_is_valid_predicate_covers_the_macro_grammar(text, visitor_name, expected):
    assert is_valid_rule_string(text, visitor_name) is expected


# ---- the rule string's name ------------------------------------------------
@pytest.mark.parametrize(
    "text,expected",
    [
        ("LR", "LR"),
        ("lr", "LR"),
        ("(rl)3", "(RL)3"),
        ("((rr)2l)2", "((RR)2L)2"),
        ("R5 L", "R5L"),
        (" L R\n", "LR"),
    ],
)
def test_rule_name_for_is_the_typed_spelling_uppercased(text, expected):
    """The name is what the user typed, not the expansion: ``(rl)3`` -> ``(RL)3``."""
    assert rule_name_for(text) == expected


def test_a_flat_rule_string_is_named_by_itself():
    """No gap between name and form for the strings every preset uses."""
    assert rule_name_for("lrn") == rules_to_string(parse_rule_string("lrn", COLOR))

