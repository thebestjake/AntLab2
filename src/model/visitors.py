"""The Visitor half of the design: four ant-type visitors.

The base class implements all four visit methods so every concrete visitor
satisfies the same interface. The three combinations a visitor
cannot handle raise IncompatibleAntTypeError instead of silently doing nothing,
which turns the pattern itself into the runtime guard against pairing, say, a
UTurnAntHeadVisitor with a ColorAntHead.

Visitors hold no rules. The ruleset lives on World (world.ruleset[state]) and
is shared by reference, so there is exactly one place to update when rules
change and no Rule copies to keep in sync.

An ant's accept() returns the Rule that was applied. That is how the model
records per-rule move stats without the visitors needing to know stats exist.
"""

from __future__ import annotations

from abc import ABC
from typing import ClassVar

from model.ants import (
    AntHead,
    ColorAntHead,
    NormalAntHead,
    StraightAntHead,
    UTurnAntHead,
)
from model.cell import WorldCell
from model.rules import GRAMMARS, Grammar, IncompatibleAntTypeError, Rule
from model.world import World


class AntHeadVisitor(ABC):
    """Applies the current ruleset to one ant head.

    Concrete subclasses set ANT_TYPE to the single ant class they can drive.
    """

    #: The one ant type this visitor is allowed to step. Set by every concrete
    #: subclass; enforced in __init__ so an unconfigured visitor fails loudly
    #: at construction instead of deep inside a tick.
    ANT_TYPE: ClassVar[type[AntHead]]

    def __init__(self, world: World):
        if getattr(self, "ANT_TYPE", None) is None:
            raise TypeError(
                f"{type(self).__name__} is abstract: set ANT_TYPE to the ant "
                f"class this visitor drives."
            )
        self._world = world

    @property
    def world(self) -> World:
        return self._world

    @property
    def name(self) -> str:
        return type(self).__name__

    @classmethod
    def grammar(cls) -> Grammar:
        """The rule-string grammar this ant type accepts.

        Looked up by class name from the single GRAMMARS table in rules.py, so
        the grammar is defined once and the visitor cannot drift from it.
        """
        return GRAMMARS[cls.__name__]

    # ---- the visitor interface ------------------------------------------
    def visit_NormalAntHead(self, ant: NormalAntHead) -> Rule:
        raise self._incompatible(ant)

    def visit_ColorAntHead(self, ant: ColorAntHead) -> Rule:
        raise self._incompatible(ant)

    def visit_StraightAntHead(self, ant: StraightAntHead) -> Rule:
        raise self._incompatible(ant)

    def visit_UTurnAntHead(self, ant: UTurnAntHead) -> Rule:
        raise self._incompatible(ant)

    def _incompatible(self, ant: AntHead) -> IncompatibleAntTypeError:
        return IncompatibleAntTypeError(
            f"{self.name} cannot step a {type(ant).__name__}; "
            f"it only handles {self.ANT_TYPE.__name__}."
        )

    # ---- shared mechanics ----------------------------------------------
    def _step(self, ant: AntHead) -> Rule:
        """Read the cell, cycle its state, turn and (usually) move the ant.

        Order matters: the rule comes from the cell's state *before* the
        increment, and the ant moves *after* turning. World.advance_cell owns
        the cell-side half so the per-state counts cannot desynchronise.

        The one exception is the stay rule (N), whose whole content is the cell
        increment: the heading is left alone and the ant is not advanced, so it
        meets the state it just wrote on its next step. Testing ``rule.moves``
        rather than comparing symbols keeps this the single step path for every
        ant type; ``moves`` is data on the Rule, like the offset is.

        Returns the applied Rule so the caller can record stats.
        """
        cell = self._world.get_cell(ant.pos_x, ant.pos_y)
        rule = self._world.step_cell(cell)
        ant.turn(rule.offset)
        if rule.moves:
            ant.advance()
        return rule

    def describe_cell(self, x: int, y: int) -> WorldCell:
        """Read-only peek: a position with no cell reads as an empty one.

        Nothing in the app calls this today -- it exists so a view that wants to
        show what is under the cursor can ask without ``get_cell`` expanding the
        world to cover it.
        """
        cell = self._world.peek_cell(x, y)
        return cell if cell is not None else WorldCell(pos_x=x, pos_y=y)


class NormalAntHeadVisitor(AntHeadVisitor):
    """Classic Langton's ant: exactly two states, L and R only."""

    ANT_TYPE = NormalAntHead

    def visit_NormalAntHead(self, ant: NormalAntHead) -> Rule:
        return self._step(ant)


class ColorAntHeadVisitor(AntHeadVisitor):
    """Many-coloured L/R ant. Mechanically identical to the normal ant; the
    difference is that the ruleset may have more than two states."""

    ANT_TYPE = ColorAntHead

    def visit_ColorAntHead(self, ant: ColorAntHead) -> Rule:
        return self._step(ant)


class StraightAntHeadVisitor(AntHeadVisitor):
    """Adds the straight-ahead rule. Any rule-string length."""

    ANT_TYPE = StraightAntHead

    def visit_StraightAntHead(self, ant: StraightAntHead) -> Rule:
        return self._step(ant)


class UTurnAntHeadVisitor(AntHeadVisitor):
    """Adds straight and u-turn rules. Any rule-string length."""

    ANT_TYPE = UTurnAntHead

    def visit_UTurnAntHead(self, ant: UTurnAntHead) -> Rule:
        return self._step(ant)


VISITOR_TYPES: dict[str, type[AntHeadVisitor]] = {
    cls.__name__: cls
    for cls in (
        NormalAntHeadVisitor,
        ColorAntHeadVisitor,
        StraightAntHeadVisitor,
        UTurnAntHeadVisitor,
    )
}


def visitor_type_for_name(name: str) -> type[AntHeadVisitor]:
    """Look up a visitor class by name.

    Raises:
        KeyError: name is not a known visitor type.
    """
    try:
        return VISITOR_TYPES[name]
    except KeyError:
        raise KeyError(
            f"Unknown visitor '{name}'. Known visitors: "
            f"{', '.join(sorted(VISITOR_TYPES))}"
        ) from None


__all__ = [
    "AntHeadVisitor",
    "ColorAntHeadVisitor",
    "NormalAntHeadVisitor",
    "StraightAntHeadVisitor",
    "UTurnAntHeadVisitor",
    "VISITOR_TYPES",
    "visitor_type_for_name",
]
