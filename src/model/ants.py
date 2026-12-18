"""Ant heads: the four concrete ant types.

Directions are ints 0..3 in screen coordinates (y grows downward):
0=up, 1=right, 2=down, 3=left, increasing clockwise. A rule is a rotation
offset applied to that, so turning is one modulo expression rather than a
per-rule branch.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING

from model.rules import DIRECTION_COUNT, UP, Rule

if TYPE_CHECKING:
    # Only for the annotations below: model.visitors imports this module, so a
    # real import here would be a cycle. `accept` is the double dispatch, and
    # this is the one place the two halves name each other.
    from model.visitors import AntHeadVisitor

# Index by direction. Screen coordinates, so up is -y.
DELTAS: tuple[tuple[int, int], ...] = ((0, -1), (1, 0), (0, 1), (-1, 0))

DIRECTION_NAMES: tuple[str, ...] = ("up", "right", "down", "left")


@dataclass
class AntHead(ABC):
    """One ant.

    Ants phase through each other and may share a cell, which is what keeps
    this class free of collision logic. ``start_x``/``start_y`` are kept so
    reset-ants can put every ant back without the model having to remember
    placement separately.

    ``ant_id``/``label`` are assigned by LangtonAntModel.add_ant, not here, so
    ids stay deterministic and the stats panel has a stable key to name each
    ant by.
    """

    pos_x: int
    pos_y: int
    direction: int = UP
    start_x: int | None = None
    start_y: int | None = None
    ant_id: int | None = None
    label: str = ""

    def __post_init__(self) -> None:
        if not 0 <= self.direction < DIRECTION_COUNT:
            raise ValueError(
                f"direction must be in 0..{DIRECTION_COUNT - 1}, "
                f"got {self.direction}"
            )
        if self.start_x is None:
            self.start_x = self.pos_x
        if self.start_y is None:
            self.start_y = self.pos_y

    # ---- movement -------------------------------------------------------
    def turn(self, offset: int) -> None:
        self.direction = (self.direction + offset) % DIRECTION_COUNT

    def advance(self) -> None:
        dx, dy = DELTAS[self.direction]
        self.pos_x += dx
        self.pos_y += dy

    @property
    def pos(self) -> tuple[int, int]:
        return (self.pos_x, self.pos_y)

    @property
    def direction_name(self) -> str:
        return DIRECTION_NAMES[self.direction]

    # ---- lifecycle ------------------------------------------------------
    def reset_to_start(self) -> None:
        """Return to the placement position facing up."""
        assert self.start_x is not None and self.start_y is not None
        self.pos_x, self.pos_y = self.start_x, self.start_y
        self.direction = UP

    def copy_state_from(self, other: AntHead) -> None:
        """Copy position/direction/identity, for ant-type switching."""
        self.pos_x, self.pos_y = other.pos_x, other.pos_y
        self.direction = other.direction
        self.start_x, self.start_y = other.start_x, other.start_y
        self.ant_id, self.label = other.ant_id, other.label

    # ---- visitor --------------------------------------------------------
    @abstractmethod
    def accept(self, visitor: AntHeadVisitor) -> Rule:
        """Dispatch to the visitor method for this ant's concrete type.

        The applied Rule is returned so the model can record per-rule move
        stats without the visitors needing to know stats exist.
        """

    def __str__(self) -> str:
        return (f"{type(self).__name__}(id={self.ant_id} "
                f"at=({self.pos_x},{self.pos_y}) dir={self.direction_name})")


class NormalAntHead(AntHead):
    def accept(self, visitor: AntHeadVisitor) -> Rule:
        return visitor.visit_NormalAntHead(self)


class ColorAntHead(AntHead):
    def accept(self, visitor: AntHeadVisitor) -> Rule:
        return visitor.visit_ColorAntHead(self)


class StraightAntHead(AntHead):
    def accept(self, visitor: AntHeadVisitor) -> Rule:
        return visitor.visit_StraightAntHead(self)


class UTurnAntHead(AntHead):
    def accept(self, visitor: AntHeadVisitor) -> Rule:
        return visitor.visit_UTurnAntHead(self)


ANT_TYPES: dict[str, type[AntHead]] = {
    cls.__name__: cls
    for cls in (NormalAntHead, ColorAntHead, StraightAntHead, UTurnAntHead)
}


def ant_type_for_name(name: str) -> type[AntHead]:
    """Look up an ant class by name.

    Raises:
        KeyError: name is not a known ant type.
    """
    try:
        return ANT_TYPES[name]
    except KeyError:
        raise KeyError(
            f"Unknown ant type '{name}'. Known types: "
            f"{', '.join(sorted(ANT_TYPES))}"
        ) from None


__all__ = [
    "ANT_TYPES",
    "AntHead",
    "ColorAntHead",
    "DELTAS",
    "DIRECTION_NAMES",
    "NormalAntHead",
    "StraightAntHead",
    "UP",
    "UTurnAntHead",
    "ant_type_for_name",
]
