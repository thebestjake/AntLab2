"""The grid: sparse cell storage plus the ruleset that drives state cycling."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence

from model.cell import Pos, WorldCell
from model.rules import Rule, RuleLookupError

# min_x, min_y, max_x, max_y, inclusive.
Bounds = tuple[int, int, int, int]


class World:
    """Owns cells and the ruleset; owns no ants.

    Ants live on LangtonAntModel, so World stays a pure field: given a cell and
    the current rules, what happens to that cell.

    Storage is sparse. Only touched cells exist, so the grid is unbounded and
    there is no width/height in the model at all.
    """

    def __init__(self, rules: Sequence[Rule] | None = None):
        self._cells: dict[Pos, WorldCell] = {}
        self._rules: list[Rule] = list(rules) if rules is not None else []
        # State distribution over touched cells only. Untouched cells are
        # unbounded in number, so including them would make state 0 useless.
        self._state_counts: Counter[int] = Counter()
        # Tracked incrementally so fit-to-content never rescans the dict.
        self._bounds: Bounds | None = None
        #: How many times the single busiest cell has been visited. Kept
        #: incrementally for the same reason ``_bounds`` is: it is the top of the
        #: heat map's colour ramp, read on every repaint, and scanning every
        #: touched cell to answer one number would cost more than the tick that
        #: changed it. The ramp is scaled to this live value on purpose -- a scale
        #: remembered from an earlier frame colours cells against a count the run
        #: has already walked past.
        self._max_visits: int = 0
        #: Positions whose state has changed since the renderer last asked.
        #: Without this the view has to diff every touched cell per ant tick, so
        #: a frame costs more the longer the pattern has been growing.
        self._dirty: set[Pos] = set()

    # ---- rules ----------------------------------------------------------
    @property
    def rules(self) -> list[Rule]:
        """The ruleset indexed by cell state: ruleset[state] -> Rule.

        These are references to the shared Rule objects in RULE_BY_SYMBOL, so
        no per-cell or per-visitor Rule copies exist.
        """
        return list(self._rules)

    @property
    def state_count(self) -> int:
        return len(self._rules)

    def rule_for_state(self, state: int) -> Rule:
        """Look up the rule for a state.

        The explicit lower bound matters: without it a negative state would
        silently index from the end of the ruleset and apply the wrong rule.

        Raises:
            RuleLookupError: no rule covers that state. Should be impossible
                in normal use because setting rules clears the world, but a
                stale cell state is a bug better surfaced than silently
                wrapped by modulo.
        """
        if not 0 <= state < len(self._rules):
            raise RuleLookupError(
                f"No rule for state {state}; ruleset has "
                f"{len(self._rules)} entries."
            )
        return self._rules[state]

    def set_rules(self, rules: Sequence[Rule]) -> None:
        """Replace the ruleset. Deliberately does not clear cells.

        LangtonAntModel.set_rules clears them, which is what keeps "changing
        rules resets the world" and "changing colours does not" as two
        separate code paths.
        """
        new_rules = list(rules)
        if not new_rules:
            raise ValueError("ruleset must contain at least one rule")
        self._rules = new_rules

    # ---- cells ----------------------------------------------------------
    def get_cell(self, x: int, y: int) -> WorldCell:
        """Return the cell at (x, y), creating it in state 0 if absent.

        This is the only way to obtain a cell, so bounds stay up to date and no
        caller can create a cell that the world does not know about.
        """
        pos = (x, y)
        cell = self._cells.get(pos)
        if cell is None:
            cell = WorldCell(pos_x=x, pos_y=y)
            self._cells[pos] = cell
            self._state_counts[0] += 1
            self._grow_bounds(x, y)
        return cell

    def peek_cell(self, x: int, y: int) -> WorldCell | None:
        """Look up a cell without creating it. Used by the renderer."""
        return self._cells.get((x, y))

    def has_cell(self, x: int, y: int) -> bool:
        return (x, y) in self._cells

    @property
    def touched_cells(self) -> Iterable[WorldCell]:
        return self._cells.values()

    @property
    def touched_positions(self) -> Iterable[Pos]:
        return self._cells.keys()

    @property
    def touched_count(self) -> int:
        """Number of cells ever visited. The rest of the grid is implicit."""
        return len(self._cells)

    @property
    def painted_count(self) -> int:
        """Cells holding a non-blank state right now -- what the canvas holds.

        Distinct from touched_count, which counts cells *ever* visited. The two
        part company as soon as a ruleset has more than two states, since a
        4-state cell returns to 0 every fourth visit.

        Derived rather than stored: ``_state_counts`` already knows how many
        touched cells sit in state 0, so touched minus those is exactly the
        painted set. A second counter here would be a second copy of the truth
        to keep in sync, which is the reason SimStats holds no cell counts.
        """
        return self.touched_count - self._state_counts.get(0, 0)

    def cells_in(self, bounds: Bounds) -> list[WorldCell]:
        """Cells inside an inclusive rect, for the renderer's visible viewport.

        Scans the sparse dict rather than the rect, so cost scales with the
        number of touched cells instead of the viewport area. Fine while the
        simulation is under a few hundred thousand cells; worth revisiting if
        profiling says otherwise.
        """
        min_x, min_y, max_x, max_y = bounds
        return [
            cell for cell in self._cells.values()
            if min_x <= cell.pos_x <= max_x and min_y <= cell.pos_y <= max_y
        ]

    # ---- cell mutation + counts ----------------------------------------
    def step_cell(self, cell: WorldCell) -> Rule:
        """Apply the current rule to a cell: read state, cycle it, count it.

        Returns the Rule that was applied, so the visitor can record per-rule
        move stats without re-reading the cell's (now stale) state.

        Keeping the read-cycle-count sequence in one method is deliberate: the
        per-state counts and the cells are then always updated together, and
        there is no way for a visitor to advance a cell and desynchronise the
        stats that back the stats panel. The running ``_max_visits`` rides along
        for the same reason: it is a fact about the cell that just moved, and
        this is the only method that sees the move.
        """
        old_state = cell.state
        rule = self.rule_for_state(old_state)

        cell.cycle_state(self.state_count)

        if cell.visit_count > self._max_visits:
            self._max_visits = cell.visit_count
        self._state_counts[old_state] -= 1
        if self._state_counts[old_state] <= 0:
            del self._state_counts[old_state]
        self._state_counts[cell.state] += 1
        self._dirty.add((cell.pos_x, cell.pos_y))
        return rule

    def take_dirty(self) -> set[Pos]:
        """The positions whose state changed since the last call, and clear them.

        Named ``take_`` because it drains: the journal exists so a renderer can
        repaint the handful of cells an ant just touched instead of rescanning
        every cell the run has ever reached. Reading it without clearing would
        hand the same cells back to the next pass, so there is no peek half of
        this pair on purpose -- the world has no idea who is watching it.

        It is worth being precise about what a "change" is here, because the heat
        map depends on it: the journal holds every cell ``step_cell`` touched, not
        every cell whose state ended up different. In a one-state ruleset a cell
        keeps the state it has on every step and is still stepped on, and its visit
        count moves each time -- which is the only number the heat map paints with.
        """
        dirty = self._dirty
        self._dirty = set()
        return dirty

    def state_counts(self) -> dict[int, int]:
        """State -> number of touched cells currently in that state."""
        return dict(self._state_counts)

    def visit_count_histogram(self) -> dict[int, int]:
        """visit_count -> how many cells were visited that many times."""
        histogram: Counter[int] = Counter()
        for cell in self._cells.values():
            histogram[cell.visit_count] += 1
        return dict(histogram)

    @property
    def max_visit_count(self) -> int:
        """How often the single busiest cell has been visited; 0 if none has.

        The heat ramp is scaled to this: the busiest cell wears the hottest colour and
        a cell visited once the coldest, and everything between is interpolated by its
        own count. That is why the number is maintained per step rather than derived
        here -- it is read on every repaint, and a ramp measured against a maximum the
        run has outgrown is a map that lies about the pattern it is drawn from.
        """
        return self._max_visits

    # ---- bounds ---------------------------------------------------------
    def _grow_bounds(self, x: int, y: int) -> None:
        if self._bounds is None:
            self._bounds = (x, y, x, y)
            return
        min_x, min_y, max_x, max_y = self._bounds
        self._bounds = (
            min(min_x, x), min(min_y, y), max(max_x, x), max(max_y, y),
        )

    @property
    def bounds(self) -> Bounds | None:
        """Inclusive bounds of all touched cells, or None if nothing touched."""
        return self._bounds

    def bounds_padded(self, pad: int = 2) -> Bounds | None:
        """Bounds grown by pad cells on each side, for camera fitting."""
        if self._bounds is None:
            return None
        min_x, min_y, max_x, max_y = self._bounds
        return (min_x - pad, min_y - pad, max_x + pad, max_y + pad)

    # ---- lifecycle ------------------------------------------------------
    def clear(self) -> None:
        """Drop all cells, keeping the ruleset. Backs the reset-ants action."""
        self._cells.clear()
        self._state_counts.clear()
        self._bounds = None
        self._max_visits = 0
        # Cells that no longer exist cannot be repainted, and a renderer that
        # drained the journal before the wipe would otherwise be handed positions
        # that now belong to a different world.
        self._dirty.clear()

    def reset(self) -> None:
        """Drop all cells and the ruleset. Backs the reset-world action."""
        self.clear()
        self._rules = []
