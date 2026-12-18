"""Rule string parsing. Pure, Qt-free, raises RuleError on invalid input.

Two grammars run in sequence here. The macro layer (``model/rule_macro.py``)
first rewrites the shorthand a user types -- ``(RL)3``, ``R5L``, ``((RR)2L)2`` --
into the flat one-symbol-per-state form, and only then does the per-ant-type
``Grammar`` check that flat string for symbols and length. The order matters:
the grammar sees only the expansion, so ``(LRU)`` is rejected for ``U`` exactly
as ``LRU`` is, and ``(RL)3`` is rejected on a NormalAnt for being 6 long rather
than for containing parentheses. Keeping the flat string as the internal form is
also what keeps ``World.rules`` a plain list indexed by state.
"""

from __future__ import annotations

from model.rule_macro import expand
from model.rules import (
    GRAMMARS,
    IGNORED_WHITESPACE,
    RULE_BY_SYMBOL,
    Grammar,
    Rule,
    RuleError,
)

# Whitespace the user may hit while a long rule string wraps in the text box.
# Shared with the macro layer so the two can never disagree about what is
# insignificant: separate lists that drift apart would make ``L R`` acceptable
# and ``(L R)`` not.
_STRIPPED = IGNORED_WHITESPACE


def normalize(text: str) -> str:
    """Collapse a rule string to just its symbols.

    Word wrap in the text box makes newlines and stray spaces common, so they
    are treated as insignificant rather than as invalid characters.
    """
    return "".join(ch for ch in text if ch not in _STRIPPED)


def rule_name_for(text: str) -> str:
    """The label a rule string is named by: as typed, whitespace-free, upper case.

    Deliberately *not* the expansion. ``(rl)3`` is named ``(RL)3`` and runs as
    ``RLRLRL``: the name is what the user typed and can find again in the rule
    box, the flat string is what the engine indexes. A flat rule string has no
    such gap -- there its name is simply itself.
    """
    return normalize(text).upper()


def grammar_for(visitor_name: str) -> Grammar:
    """Look up an ant type's grammar.

    Raises:
        KeyError: visitor_name is not a known ant type.
    """
    try:
        return GRAMMARS[visitor_name]
    except KeyError:
        raise KeyError(
            f"Unknown ant type '{visitor_name}'. "
            f"Known types: {', '.join(sorted(GRAMMARS))}"
        ) from None


def parse_rule_string(text: str, visitor_name: str) -> tuple[Rule, ...]:
    """Translate a rule string into a ruleset indexed by cell state.

    Index i of the result is the rule applied when a cell is in state i, so
    len(result) is the number of cell states in the simulation.

    The macro grammar runs first: groups and repeat counts are expanded, and the
    grammar's symbol and length checks then apply to that expansion. So
    ``((RR)2L)2`` and ``RRRRLRRRRL`` are the same ruleset, and ``(RL)3`` and
    ``RLRLRL`` are too.

    Symbols are matched case-insensitively: "lr", "LR" and "Lr" all give
    the same ruleset, and the canonical upper-case spelling is what the
    ruleset and both rule boxes show afterwards.

    Raises:
        RuleError: the string is empty, has unbalanced parentheses or an
            unusable repeat count, expands past the macro layer's limit,
            contains a symbol the ant type does not accept, or violates the ant
            type's length constraint.
        KeyError: visitor_name is not a known ant type.
    """
    grammar = grammar_for(visitor_name)

    typed = normalize(text)
    if not typed:
        raise RuleError("Rule string is empty. "
                        f"{visitor_name} needs {grammar.describe_length()}.")

    symbols = expand(typed)

    bad = sorted({grammar.canonical(ch) for ch in symbols if not grammar.accepts(ch)})
    if bad:
        raise RuleError(
            f"'{''.join(bad)}' not valid for {visitor_name} "
            f"(allowed: {grammar.describe_symbols()})."
        )

    if len(symbols) < grammar.min_len or (
        grammar.max_len is not None and len(symbols) > grammar.max_len
    ):
        raise RuleError(
            f"{visitor_name} needs {grammar.describe_length()}, "
            f"got {len(symbols)}{expansion_note(typed, symbols)}."
        )

    return tuple(RULE_BY_SYMBOL[grammar.canonical(ch)] for ch in symbols)


def expansion_note(typed: str, symbols: str) -> str:
    """Why a length rejection quotes a number the user did not type, if any.

    ``R5L`` is three characters long, so a message saying "got 6" reads as
    though the count had been ignored. Naming the expansion says which string was
    measured. Answers "" for a flat rule string, which needs no explaining.
    """
    if symbols == typed:
        return ""
    return f" ({typed} expands to {symbols})"


def is_valid_rule_string(text: str, visitor_name: str) -> bool:
    """Convenience predicate for callers that only need a yes/no."""
    try:
        parse_rule_string(text, visitor_name)
    except (RuleError, KeyError):
        return False
    return True


def rules_to_string(rules: list[Rule] | tuple[Rule, ...]) -> str:
    """Render a ruleset back to a rule string, for the text box and presets."""
    return "".join(rule.symbol for rule in rules)
