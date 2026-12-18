"""Rules, per-ant-type grammars, and the rule-related exceptions.

Directions are ints 0..3 (0=up, 1=right, 2=down, 3=left, clockwise). A rule is
then just a rotation offset applied to that direction, which keeps turning
logic to a single modular arithmetic expression instead of per-rule lambdas.
The one rule that is not a turn -- N, which leaves the ant where it is -- rides
along as a flag on the same dataclass rather than as a second kind of object.
"""

from __future__ import annotations

from dataclasses import dataclass

# Direction constants. Clockwise ordering so a positive offset turns clockwise.
UP, RIGHT, DOWN, LEFT = 0, 1, 2, 3
DIRECTION_COUNT = 4

# Whitespace the user may hit while a long rule string wraps in the text box.
# It lives here rather than in rule_parser so that the flat parser and the macro
# expander (model/rule_macro.py) agree on what is insignificant: two lists of
# ignored characters that drift apart would make ``L R`` valid and ``(L R)`` not.
IGNORED_WHITESPACE = " \t\r\n"


class RuleError(ValueError):
    """Raised when a rule string is invalid for the selected ant type."""


class IncompatibleAntTypeError(TypeError):
    """Raised when a visitor is handed an ant head it cannot drive.

    This is the runtime half of "you can't put a uturn rule on the color ant":
    the grammar catches it at input time, this catches it if a visitor and an
    ant are ever paired incorrectly in code.
    """


class RuleLookupError(KeyError):
    """Raised when a cell state has no rule in the current ruleset."""


@dataclass(frozen=True, slots=True)
class Rule:
    """One turn instruction.

    ``offset`` is added to the ant's direction modulo 4: L=-1, S=0, R=+1, U=+2,
    and N=0. ``symbol`` is kept so a ruleset can be rendered back to a rule
    string, which is what the preset system and the rule text box need.

    ``moves`` is whether the ant advances afterwards. It cannot be derived from
    ``offset``: S and N both leave the heading alone, and the only difference
    between them is that S steps forward while N stays on the cell it is on.
    """

    symbol: str
    name: str
    offset: int
    moves: bool = True

    def apply(self, direction: int) -> int:
        return (direction + self.offset) % DIRECTION_COUNT


# Exactly five Rule objects exist for the whole program. World.ruleset holds
# references to these, so there are never duplicate Rule instances floating
# around and recolouring/reordering never has to rebuild Rule objects.
RULE_BY_SYMBOL: dict[str, Rule] = {
    "L": Rule("L", "turn_left", -1),
    "R": Rule("R", "turn_right", 1),
    "S": Rule("S", "straight", 0),
    "U": Rule("U", "uturn", 2),
    # N is the cell-only rule: the state still increments, the ant does not
    # travel. Its name is "stay" rather than "no_move" because the cell does
    # move on -- one state forward.
    "N": Rule("N", "stay", 0, moves=False),
}



@dataclass(frozen=True, slots=True)
class Grammar:
    """Which symbols an ant type accepts and how long the rule string may be.

    ``symbols`` is stored canonical (upper case) because it doubles as the list
    printed in the grammar hint and in rejection messages. Matching is
    case-insensitive: making the user hold shift for every symbol is a tax with
    no upside, and to a reader ``lr`` and ``LR`` mean the same thing.
    """

    symbols: str
    min_len: int
    max_len: int | None      # None = unbounded number of states

    @property
    def symbol_set(self) -> frozenset[str]:
        return frozenset(self.symbols)

    def accepts(self, symbol: str) -> bool:
        """Whether the grammar allows ``symbol`` in either case."""
        return symbol.upper() in self.symbol_set

    def canonical(self, symbol: str) -> str:
        """The upper-case spelling, i.e. the RULE_BY_SYMBOL key."""
        return symbol.upper()

    def describe_symbols(self) -> str:
        return " ".join(self.symbols)

    def describe_length(self) -> str:
        if self.max_len is None:
            if self.min_len <= 1:
                return "any length"
            return f"{self.min_len} or more rules"
        if self.min_len == self.max_len:
            return f"exactly {self.max_len} rules"
        return f"{self.min_len} to {self.max_len} rules"


# Keyed by visitor class name. Visitor classes expose the same grammar through
# a GRAMMAR class attribute; this mapping is the lookup used by string-based
# APIs (presets, controller) that only know the name.
#
# N (stay) is deliberately absent from the Normal ant's grammar: Langton's ant
# is the two-state L/R machine, and a rule that never moves it collapses that
# machine into one blinking cell. This table is what rejects N for it, so the
# user gets the usual grammar message on the status line instead of an
# exception partway through a run.
GRAMMARS: dict[str, Grammar] = {
    "NormalAntHeadVisitor":   Grammar("LR", 2, 2),
    "ColorAntHeadVisitor":    Grammar("LRN", 2, None),
    "StraightAntHeadVisitor": Grammar("LRSN", 2, None),
    "UTurnAntHeadVisitor":    Grammar("LRSUN", 2, None),
}

# A safe starting rule string per ant type, used when a loaded/persisted rule
# string turns out to be invalid for the newly selected ant type.
DEFAULT_RULE_STRINGS: dict[str, str] = {
    "NormalAntHeadVisitor": "LR",
    "ColorAntHeadVisitor": "LR",
    "StraightAntHeadVisitor": "LRS",
    "UTurnAntHeadVisitor": "LRSU",
}
