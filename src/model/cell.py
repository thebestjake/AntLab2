"""A single cell of the (infinite) grid."""

from __future__ import annotations

from dataclasses import dataclass

Pos = tuple[int, int]


@dataclass(slots=True)
class WorldCell:
    """One grid cell.

    Only cells an ant has touched ever exist; untouched cells are implied to be
    in state 0. That is what lets the grid be unbounded without a fixed width
    and height in the model.

    ``last_visited`` and ``last_state`` were dropped early: a
    cell holding an AntHead reference keeps dead ants alive, ants are allowed to
    share a cell, and a tick is atomic so no observer can see an intermediate
    state. ``visit_count`` replaces them and feeds the heat map.
    """

    pos_x: int
    pos_y: int
    state: int = 0
    visit_count: int = 0

    @property
    def pos(self) -> Pos:
        return (self.pos_x, self.pos_y)

    def cycle_state(self, state_count: int) -> int:
        """Advance to the next state (mod state_count) and return the old state.

        The old state is returned so the caller (World) can move this cell's
        contribution in its per-state counts. Cell itself keeps no counters it
        would have to keep in sync, which is why the bookkeeping lives in World.
        """
        if state_count < 1:
            raise ValueError("state_count must be at least 1")
        previous = self.state
        self.state = (previous + 1) % state_count
        self.visit_count += 1
        return previous
