"""Tests for the macro layer: groups, repeat counts, and the expansion cap.

The expander is deliberately grammar-blind, so nothing here mentions ant types:
what a symbol *means* is model/rule_parser.py's and model/rules.py's business.
These tests pin the expansion itself and the syntax errors only.
"""

from __future__ import annotations

import pytest

from model.rule_macro import MAX_EXPANDED_RULE_LENGTH, expand
from model.rules import RuleError


# ---- the four shapes the language exists for -------------------------------
@pytest.mark.parametrize(
    "text,expected",
    [
        ("(RL)", "RL"),
        ("(RL)3", "RLRLRL"),
        ("R5L", "RRRRRL"),
        ("((RR)2L)2", "RRRRLRRRRL"),
    ],
)
def test_the_documented_examples_expand(text: str, expected: str) -> None:
    assert expand(text) == expected


def test_a_group_without_a_count_is_just_its_contents() -> None:
    """Parentheses alone add nothing; they only bound what a count copies."""
    assert expand("(LR)(SR)") == "LRSR"


def test_a_count_copies_the_whole_group_not_its_last_symbol() -> None:
    assert expand("(RL)3") == "RLRLRL"
    assert expand("RL3") == "RLLL"


def test_a_count_is_the_total_copies_not_extra_copies() -> None:
    """``R5`` is five R in total, which is how ``(RL)5`` reads too."""
    assert expand("R5") == "RRRRR"
    assert len(expand("R5")) == 5


def test_counts_apply_outside_in_through_nested_groups() -> None:
    """The worked example: the inner pair is copied before the outer group is."""
    assert expand("((RR)2L)2") == "RRRRL" * 2 == "RRRRLRRRRL"


def test_a_count_inside_a_group_counts_inside_the_repetition() -> None:
    assert expand("(R2L)2") == "RRLRRL"


# ---- counts ----------------------------------------------------------------
def test_a_multi_digit_count_is_one_number_not_three() -> None:
    assert expand("R12") == "R" * 12
    assert expand("(RL)12") == "RL" * 12


def test_count_one_is_the_identity() -> None:
    assert expand("R1") == "R"
    assert expand("(RL)1") == "RL"


def test_a_count_may_follow_a_closed_counted_group() -> None:
    """Counts attach to terms, never to each other."""
    assert expand("(R2)3") == "RR" * 3


def test_deep_nesting_without_counts_is_plain_nesting() -> None:
    assert expand("(((R)))") == "R"


def test_nested_counts_multiply() -> None:
    assert expand("((((R)2)2)2)2") == "R" * 16


# ---- what the expander does NOT do -----------------------------------------
def test_flat_rule_strings_pass_through_unchanged() -> None:
    """The macro layer must be invisible to every rule string typed so far."""
    for text in ["LR", "RL", "LRSUN", "LRRRRRLLR", "LR" * 32]:
        assert expand(text) == text


def test_expansion_is_idempotent() -> None:
    """A flat result re-expands to itself, so no caller can double-apply harm."""
    assert expand(expand("((RR)2L)2")) == "RRRRLRRRRL"


def test_case_is_preserved_for_the_parser_to_fold() -> None:
    """Folding is the parser's job: it is what keeps Rule singletons unique."""
    assert expand("(rl)3") == "rlrlrl"
    assert expand("r5l") == "rrrrrl"


@pytest.mark.parametrize(
    "text,expected",
    [
        ("(R L)2", "RLRL"),
        ("( R L ) 2", "RLRL"),
        ("R 5 L", "RRRRRL"),
        ("((R R)2 L)2", "RRRRLRRRRL"),
        ("(\nRL\n)3", "RLRLRL"),
    ],
)
def test_whitespace_is_insignificant_inside_and_around_groups(
    text: str, expected: str
) -> None:
    """The box wraps, so a newline can land anywhere, including inside a group."""
    assert expand(text) == expected


def test_unknown_characters_are_passed_through_for_the_grammar_to_reject() -> None:
    """One layer expands, one validates: 'X' must not become a syntax error."""
    assert expand("(XY)2") == "XYXY"
    assert expand("!LR") == "!LR"
    assert expand("hello") == "hello"


# ---- syntax errors ---------------------------------------------------------
def test_unclosed_group_names_the_open_paren_position() -> None:
    with pytest.raises(RuleError) as exc:
        expand("(RL")
    assert "Unclosed group" in str(exc.value)
    assert "position 0" in str(exc.value)


def test_the_unclosed_paren_is_the_one_named_in_the_message() -> None:
    """``R(L(RL)``: the inner group is closed, so the outer one is the error."""
    with pytest.raises(RuleError) as exc:
        expand("R(L(RL)")
    assert "position 1" in str(exc.value)


def test_a_stray_close_paren_is_not_silently_dropped() -> None:
    with pytest.raises(RuleError) as exc:
        expand("RL)")
    assert "Unexpected ')'" in str(exc.value)


def test_a_count_with_nothing_before_it_is_rejected() -> None:
    for text in ["3R", "123", "(RL)2 7"]:
        with pytest.raises(RuleError) as exc:
            expand(text)
        assert "nothing to repeat" in str(exc.value)


def test_empty_group_is_rejected_rather_than_erased() -> None:
    for text in ["()", "(RL)2()", "(())"]:
        with pytest.raises(RuleError) as exc:
            expand(text)
        assert "Empty group" in str(exc.value)


@pytest.mark.parametrize("text", ["R0", "(RL)0", "L(R0)L"])
def test_a_zero_count_is_rejected(text: str) -> None:
    """A count of 0 deletes states, which is never what a count is for."""
    with pytest.raises(RuleError) as exc:
        expand(text)
    assert "repeat count of 0" in str(exc.value)


def test_whitespace_only_input_expands_to_empty() -> None:
    assert expand("  \t\n") == ""
    assert expand("") == ""


# ---- the expansion cap ------------------------------------------------------
def test_a_count_past_the_cap_is_rejected_before_allocating() -> None:
    with pytest.raises(RuleError) as exc:
        expand(f"R{MAX_EXPANDED_RULE_LENGTH + 1}")
    assert str(MAX_EXPANDED_RULE_LENGTH) in str(exc.value)


def test_nested_counts_cannot_blow_past_the_cap() -> None:
    """9^9 states: the cap has to be checked as we go, not after."""
    with pytest.raises(RuleError):
        expand("((((R9)9)9)9)")


def test_an_absurd_literal_count_cannot_hang_the_parser() -> None:
    """A 60-digit count is a big int; the cap fires on the multiply, not the alloc."""
    with pytest.raises(RuleError):
        expand(f"R{'9' * 60}")


def test_the_cap_applies_to_the_whole_expansion_not_one_term() -> None:
    """Many small terms together still cannot exceed the limit."""
    with pytest.raises(RuleError):
        expand("(RL)" * 600)


def test_a_rule_string_exactly_at_the_cap_is_allowed() -> None:
    assert len(expand(f"R{MAX_EXPANDED_RULE_LENGTH}")) == MAX_EXPANDED_RULE_LENGTH
