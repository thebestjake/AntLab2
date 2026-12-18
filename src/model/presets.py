"""Named configurations for the "Presets" panel.

A preset is a *visitor* plus a rule string plus where the ants start -- the
shape the Visitor pattern forces on the app. A rule string is only valid for
the visitor paired with it, because each visitor declares its own grammar
(model/rules.py::GRAMMARS):

    NormalAntHeadVisitor   LR    exactly 2 rules
    ColorAntHeadVisitor    LR    2 or more rules
    StraightAntHeadVisitor LRS   2 or more rules
    UTurnAntHeadVisitor    LRSU  2 or more rules

That is why "Fisheye (RLR)" names a ColorAnt and not a NormalAnt: a
3-character string is rejected outright by NormalAntHeadVisitor.
tests/test_presets.py parses every preset against its own visitor's grammar, so
a preset that drifts away from its grammar fails the suite instead of erroring
at runtime.

The notes are *measured*, not folklore. Several confident claims turned out to be
wrong once measured -- "RRLL halts", "RRL is bounded", "LRU is the only bounded
preset", "RLRL visits the same cells as LR" -- and each note now states what the
pattern actually does, with the step counts the claim came from. Re-run
``python tools/measure_rules.py`` from the repo root to regenerate the numbers,
and run tests/test_presets.py to re-check the ones cheap enough to re-verify.

Turn characters: L=left, R=right, S=straight, U=u-turn, N=stay (the ant keeps
its heading and its cell; only the cell's state moves on). One character per
cell state, so the string's length *is* the number of cell states in play. N is
not offered to the NormalAnt: its grammar is exactly two L/R rules.

Preset rule strings are deliberately written flat even where the macro grammar
would let them be shorter (`LRRRRRLLR` rather than `LR(R)5LLR`): a preset is a
name for one specific ruleset, and the flat spelling is the same string the
engine indexes and the rule box shows after loading. The shorthand exists for
people typing rules, not for naming them.
"""

from __future__ import annotations

from dataclasses import dataclass

from model.ants import DIRECTION_NAMES
from model.ants import UP as ANT_UP
from model.rule_parser import is_valid_rule_string
from model.visitors import VISITOR_TYPES


@dataclass(frozen=True)
class AntPlacement:
    """Where one ant starts and which way it faces.

    Facing is not cosmetic: four ants stacked on one cell all facing up trace
    one ant's path four times, whereas one facing each way is what produces the
    classic 4-fold symmetric Langton pattern.
    """

    x: int = 0
    y: int = 0
    direction: int = ANT_UP

    @property
    def direction_name(self) -> str:
        """A property, matching AntHead.direction_name.

        Both classes answer "which way is this ant facing"; having one spelled
        `x.direction_name` and the other `x.direction_name()` is the kind of
        near-miss that reads as a bug to whoever calls it next.
        """
        return DIRECTION_NAMES[self.direction]


@dataclass(frozen=True)
class Preset:
    """A named simulation configuration."""

    key: str
    label: str
    visitor_name: str
    rule_string: str
    ants: tuple[AntPlacement, ...] = (AntPlacement(),)
    note: str = ""

    @property
    def ant_count(self) -> int:
        return len(self.ants)

    @property
    def states(self) -> int:
        """Cell states in play, which is the rule string's length."""
        return len(self.rule_string)

    @property
    def ant_type_label(self) -> str:
        """Short name for the visitor, so the AntType combo stays readable."""
        return visitor_label(self.visitor_name)

    def is_valid(self) -> bool:
        """Whether this preset's rule string satisfies its visitor's grammar."""
        return is_valid_rule_string(self.rule_string, self.visitor_name)


def visitor_label(visitor_name: str) -> str:
    """`"NormalAntHeadVisitor"` -> `"Normal"`. Display only, never persisted."""
    return visitor_name.removesuffix("AntHeadVisitor")


#: The ant types, in the order the AntType combo shows them. Sourced from the
#: visitor registry so a new visitor appears in the UI without a second list to
#: remember to update.
ALL_VISITOR_NAMES: tuple[str, ...] = tuple(VISITOR_TYPES)


# One ant type per preset, by design: the visitor is chosen for the whole world,
# not per ant, so a preset that mixed types could not run. Every span/step
# figure below was measured against this engine; see the module docstring.
PRESETS: tuple[Preset, ...] = (
    Preset(
        key="langton",
        label="Langton (LR)",
        visitor_name="NormalAntHeadVisitor",
        rule_string="LR",
        note="Langton's ant. Roughly 10k steps of irregular wandering, then a "
        "permanent diagonal highway: the period is 104 steps, and each period "
        "shifts the ant (+2, +2) and touches 22 never-before-touched cells "
        "(measured over four consecutive periods from t=10000; the ant's facing "
        "is unchanged, which is what makes it a period). Overall span 241x211 "
        "at 20k steps, 1779x1750 at 100k.",
    ),
    Preset(
        key="four_corners",
        label="4-fold symmetric LR",
        visitor_name="NormalAntHeadVisitor",
        rule_string="LR",
        ants=(
            AntPlacement(0, 0, 0),
            AntPlacement(0, 0, 1),
            AntPlacement(0, 0, 2),
            AntPlacement(0, 0, 3),
        ),
        note="Four Langton ants stacked on one cell, one facing each way. The "
        "highways cancel instead of escaping, so growth stays slow and square: "
        "89x89 at 2k steps, 283x283 at 20k, 633x633 at 100k. Same cell with all "
        "four facing up instead grows like a lone ant (3788x3799 at 100k), so "
        "the facing really matters.",
    ),
    Preset(
        key="rlr",
        label="Fisheye (RLR)",
        visitor_name="ColorAntHeadVisitor",
        rule_string="RLR",
        note="3 states, so this needs a ColorAnt: NormalAntHeadVisitor rejects "
        "any rule string that is not exactly 2 long. Grows outward forever, "
        "slowly and unevenly -- the span is never square (74x40 at 20k steps, "
        "120x68 at 100k).",
    ),
    Preset(
        key="rrl",
        label="Fast spreader (RRL)",
        visitor_name="ColorAntHeadVisitor",
        rule_string="RRL",
        note="3 states. Expands fast and unbounded: about one grid cell of span "
        "per 18 steps (1112x1113 at 20k, 5556x5558 at 100k). The textbook claim "
        "that RRL is bounded is simply wrong.",
    ),
    Preset(
        key="rrll",
        label="Slow box (RRLL)",
        visitor_name="ColorAntHeadVisitor",
        rule_string="RRLL",
        note="4 states. Box that keeps creeping outward (25x32 at 20k, 40x52 at "
        "100k). Slow, but not actually bounded -- 'RRLL halts' is folklore.",
    ),
    Preset(
        key="rrr",
        label="Trivial loop (RRR)",
        visitor_name="ColorAntHeadVisitor",
        rule_string="RRR",
        note="4 states, always turning right. Walks a 4-cell loop forever: 4 "
        "touched cells at every step count from 2k to 100k. Handy for "
        "sanity-checking the tick, and bounded for a boring reason -- each cell "
        "is back to state 0 by the time the ant comes around again.",
    ),
    Preset(
        key="lrlr",
        label="Mirrored highway (RLRL)",
        visitor_name="ColorAntHeadVisitor",
        rule_string="RLRL",
        note="4 states. This is Langton's ant reflected in the y axis: its cell "
        "set is exactly {(-x, y)} of LR's, verified equal at 100, 500, 1000, "
        "2000, 5000 and 20000 steps. Its highway also has period 104 and 22 new "
        "cells per period, but shifts (-2, +2). It looks different from LR only "
        "because 3 of the 4 states render as non-blank.",
    ),
    Preset(
        key="filled_box",
        label="Filled box (LRRRRRLLR)",
        visitor_name="ColorAntHeadVisitor",
        rule_string="LRRRRRLLR",
        note="9 states, so this needs a ColorAnt. Grows as a square that it "
        "paints solid from the inside out: span 18x18 at 2k steps, 38x38 at "
        "20k, 132x132 at 100k, 180x180 at 200k, and the span is square at every "
        "one of those counts. It never leaves holes behind -- touched cells "
        "divided by bounding-square area is 0.96 at 20k and 1.000 at 100k, with "
        "only 8 misses in 32,400 cells at 200k. Roughly 97% of touched cells "
        "are painted at any moment (state 2 alone holds ~70% of them), which is "
        "what makes this read as a filled block rather than a pattern.",
    ),
    Preset(
        key="stay_blob",
        label="Stay blob (LRN)",
        visitor_name="ColorAntHeadVisitor",
        rule_string="LRN",
        note="3 states, one of them a stay, so the ant spends a step parked on "
        "the cell it is already standing on. Grows forever and erases almost "
        "nothing: touched and painted are equal from 20k steps on -- 2,325 vs "
        "2,324 at 20k (span 134x105) and both 14,901 at 100k (span 1,277x1,248). "
        "Plain LR paints far less of what it touches at the same step count, "
        "which is what makes this read as a solid blob rather than a track.",
    ),
    Preset(
        key="stay_trap",
        label="Stay trap (LLN)",
        visitor_name="ColorAntHeadVisitor",
        rule_string="LLN",
        note="Two lefts and a stay. The stay is what closes the loop: the ant is "
        "locked in a 2x2 block -- 4 touched cells, 4 painted, 2x2 span at every "
        "count from 2k to 100k -- repeating a 12-step cycle (the exact "
        "position+facing+per-cell-state signature first seen at tick 4 repeats "
        "at tick 16), 8 of those steps L and 4 of them N. The same two Ls "
        "without the stay is Langton's ant and wanders off, so this is the "
        "clearest demonstration of what N costs an ant.",
    ),
    Preset(
        key="straight_lrs",
        label="Diagonal lane (LRS)",
        visitor_name="StraightAntHeadVisitor",
        rule_string="LRS",
        note="One straight step per cycle pulls the ant into a narrow diagonal "
        "lane: 3x2224 at 20k steps, 3x11113 at 100k. Almost every touched cell "
        "stays painted.",
    ),
    Preset(
        key="straight_lrss",
        label="Straight box (LRSS)",
        visitor_name="StraightAntHeadVisitor",
        rule_string="LRSS",
        note="Two states that turn, two that go straight. Grows roughly as a "
        "square: 49x52 at 20k steps, 87x88 at 100k.",
    ),
    Preset(
        key="straight_line",
        label="Straight line (SRSS)",
        visitor_name="StraightAntHeadVisitor",
        rule_string="SRSS",
        note="Never turns. Draws a 1-cell-wide ray: exactly as many touched "
        "cells as steps (1x100000 at 100k). Useful for confirming S really is a "
        "zero offset and that the tick rate is honest.",
    ),
    Preset(
        key="stay_lane",
        label="Stay lane (LRSN)",
        visitor_name="StraightAntHeadVisitor",
        rule_string="LRSN",
        note="4 states, and the stay paces a straight lane that is exactly 3 "
        "cells wide: span 3x2,002 at 20k steps, 3x10,002 at 100k, with touched "
        "equal to painted at every count (30,002 at 100k). The rule tallies "
        "settle at four L, four R, one S and one N per ten steps (measured over "
        "100k steps: L 40,001, R 40,000, S 10,000, N 9,999), and the lane "
        "advances one row per ten steps on average -- the ant's y is -200 at 2k, "
        "-2,000 at 20k and -10,000 at 100k, though it oscillates by a cell or "
        "two inside any short window.",
    ),
    Preset(
        key="uturn_lru",
        label="Bounded u-turn (LRU)",
        visitor_name="UTurnAntHeadVisitor",
        rule_string="LRU",
        note="The u-turn rule traps the ant: 10 touched cells and a 3x4 span at "
        "every step count from 2k to 100k, with the painted count oscillating "
        "between 4 and 8. Bounded like RRR, but unlike RRR it never settles into "
        "a short loop, so the canvas keeps moving.",
    ),
    Preset(
        key="uturn_lrsu",
        label="U-turn wander (LRSU)",
        visitor_name="UTurnAntHeadVisitor",
        rule_string="LRSU",
        note="All four symbols, so every rule is reachable. Grows, but far "
        "slower than plain LR: 45x54 at 20k steps, 69x84 at 100k.",
    ),
)

PRESET_BY_KEY: dict[str, Preset] = {p.key: p for p in PRESETS}


def get_preset(key: str) -> Preset:
    try:
        return PRESET_BY_KEY[key]
    except KeyError:
        raise KeyError(
            f"unknown preset {key!r}; choose from {sorted(PRESET_BY_KEY)}"
        ) from None


def presets_for_visitor(visitor_name: str) -> tuple[Preset, ...]:
    """The presets whose rule string belongs to `visitor_name`."""
    if visitor_name not in VISITOR_TYPES:
        raise KeyError(f"unknown visitor {visitor_name!r}")
    return tuple(p for p in PRESETS if p.visitor_name == visitor_name)
