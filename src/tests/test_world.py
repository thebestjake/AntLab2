"""Tests for World: sparse cells, ruleset indexing, counts, bounds."""

from __future__ import annotations

import pytest

from model.rules import RULE_BY_SYMBOL, RuleLookupError
from model.world import World

LR = [RULE_BY_SYMBOL["L"], RULE_BY_SYMBOL["R"]]


# ---- cells -----------------------------------------------------------------
def test_get_cell_creates_in_state_zero():
    world = World(LR)
    cell = world.get_cell(3, -4)
    assert (cell.pos_x, cell.pos_y, cell.state, cell.visit_count) == (3, -4, 0, 0)
    assert world.touched_count == 1


def test_get_cell_is_idempotent():
    world = World(LR)
    first = world.get_cell(1, 2)
    second = world.get_cell(1, 2)
    assert first is second
    assert world.touched_count == 1


def test_peek_cell_does_not_create():
    world = World(LR)
    assert world.peek_cell(5, 5) is None
    assert world.has_cell(5, 5) is False
    assert world.touched_count == 0


def test_negative_coordinates_work():
    """Unbounded grid means far-negative cells must be as valid as far-positive."""
    world = World(LR)
    world.get_cell(-10_000, -10_000)
    world.get_cell(10_000, 10_000)
    assert world.touched_count == 2
    assert world.bounds == (-10_000, -10_000, 10_000, 10_000)


# ---- the state transition --------------------------------------------------
def test_step_cell_cycles_and_reports_rule():
    world = World(LR)
    cell = world.get_cell(0, 0)

    rule = world.step_cell(cell)
    assert rule is RULE_BY_SYMBOL["L"]
    assert (cell.state, cell.visit_count) == (1, 1)

    rule = world.step_cell(cell)
    assert rule is RULE_BY_SYMBOL["R"]
    assert (cell.state, cell.visit_count) == (0, 2)


def test_step_cell_wraps_at_state_count():
    world = World([RULE_BY_SYMBOL[s] for s in "LRS"])
    cell = world.get_cell(0, 0)
    for _ in range(4):
        world.step_cell(cell)
    assert cell.state == 1
    assert cell.visit_count == 4


def test_step_cell_on_empty_ruleset_raises_lookup():
    world = World()
    cell = world.get_cell(0, 0)
    with pytest.raises(RuleLookupError):
        world.step_cell(cell)


# ---- state counts ----------------------------------------------------------
def test_state_counts_sum_to_touched_count():
    """Core invariant: every touched cell is counted in exactly one state."""
    world = World([RULE_BY_SYMBOL[s] for s in "LRSLRS"])
    for i in range(40):
        cell = world.get_cell(i % 7, i // 7)
        for _ in range(i % 5):
            world.step_cell(cell)
    assert sum(world.state_counts().values()) == world.touched_count


def test_state_counts_track_transitions():
    world = World(LR)
    a = world.get_cell(0, 0)
    b = world.get_cell(1, 0)
    assert world.state_counts() == {0: 2}

    world.step_cell(a)
    assert world.state_counts() == {0: 1, 1: 1}

    world.step_cell(a)          # back to 0
    assert world.state_counts() == {0: 2}

    world.step_cell(a)
    world.step_cell(b)
    assert world.state_counts() == {1: 2}


def test_zero_count_states_are_pruned():
    world = World(LR)
    cell = world.get_cell(0, 0)
    world.step_cell(cell)
    world.step_cell(cell)
    assert 1 not in world.state_counts()


def test_painted_count_is_the_non_blank_cells():
    """What the canvas holds, as opposed to what has ever been touched.

    The Stats panel now shows the two numbers side by side, so the difference
    between them has to be pinned somewhere: on LR a cell steps straight back to
    blank, and a touched cell in state 0 is drawn as nothing at all.
    """
    world = World(LR)
    a = world.get_cell(0, 0)
    b = world.get_cell(1, 0)
    assert world.painted_count == 0

    world.step_cell(a)
    assert world.painted_count == 1

    world.step_cell(a)          # back to blank, but still a touched cell
    assert world.painted_count == 0
    assert world.touched_count == 2

    world.step_cell(a)
    world.step_cell(b)
    assert world.painted_count == 2


def test_painted_count_follows_the_multi_state_ramp():
    """A cell parked in state 2 is still painted; back at 0 it is not."""
    world = World([RULE_BY_SYMBOL[s] for s in "LRS"])
    cell = world.get_cell(0, 0)

    world.step_cell(cell)   # 0 -> 1
    world.step_cell(cell)   # 1 -> 2
    assert world.state_counts() == {2: 1}
    assert world.painted_count == 1

    world.step_cell(cell)   # 2 -> 0, wrapping the 3-state ramp
    assert world.state_counts() == {0: 1}
    assert world.painted_count == 0
    assert world.touched_count == 1


def test_painted_count_drops_when_the_cells_are_cleared():
    world = World(LR)
    world.step_cell(world.get_cell(0, 0))
    assert world.painted_count == 1

    world.clear()
    assert world.painted_count == 0
    assert world.touched_count == 0


def test_visit_count_histogram():
    world = World(LR)
    a = world.get_cell(0, 0)
    world.get_cell(1, 0)          # never stepped, so visit_count stays 0
    world.step_cell(a)
    world.step_cell(a)
    assert world.visit_count_histogram() == {0: 1, 2: 1}
    assert sum(world.visit_count_histogram().values()) == world.touched_count


# ---- the busiest cell ------------------------------------------------------
def test_max_visit_count_tracks_the_busiest_cell():
    world = World(LR)
    assert world.max_visit_count == 0

    busy = world.get_cell(0, 0)
    quiet = world.get_cell(1, 0)
    for _ in range(3):
        world.step_cell(busy)
    world.step_cell(quiet)

    assert world.max_visit_count == 3
    assert quiet.visit_count == 1


def test_max_visit_count_ignores_cells_that_were_only_touched():
    """A cell the renderer has created but no ant has stepped on has no history."""
    world = World(LR)
    world.get_cell(0, 0)
    assert world.max_visit_count == 0


def test_max_visit_count_never_runs_backwards_as_a_cell_cycles():
    """A 4-state cell returns to state 0 every fourth visit; its count does not."""
    world = World([RULE_BY_SYMBOL[symbol] for symbol in "LRS"])
    cell = world.get_cell(0, 0)
    for _ in range(4):
        world.step_cell(cell)
        assert world.max_visit_count == cell.visit_count
    assert world.max_visit_count == 4


def test_max_visit_count_is_reset_with_the_cells():
    """Clear empties the cells, so the run's history ends with them."""
    world = World(LR)
    world.step_cell(world.get_cell(0, 0))
    assert world.max_visit_count == 1

    world.clear()
    assert world.max_visit_count == 0

    world.reset()
    assert world.max_visit_count == 0


# ---- ruleset ---------------------------------------------------------------
def test_set_rules_rejects_empty():
    world = World(LR)
    with pytest.raises(ValueError):
        world.set_rules([])


def test_set_rules_does_not_clear_cells():
    """Colour/rule plumbing depends on World.clear() being separate from here."""
    world = World(LR)
    cell = world.get_cell(0, 0)
    world.step_cell(cell)
    world.set_rules([RULE_BY_SYMBOL[s] for s in "LRS"])
    assert world.touched_count == 1
    assert world.state_count == 3


def test_rule_for_state_out_of_range():
    world = World(LR)
    assert world.rule_for_state(1) is RULE_BY_SYMBOL["R"]
    with pytest.raises(RuleLookupError):
        world.rule_for_state(2)
    with pytest.raises(RuleLookupError):
        world.rule_for_state(-1)


def test_rules_property_is_a_copy():
    world = World(LR)
    rules = world.rules
    rules.append(RULE_BY_SYMBOL["S"])
    assert world.state_count == 2


# ---- lifecycle -------------------------------------------------------------
def test_clear_keeps_rules():
    world = World(LR)
    world.get_cell(0, 0)
    world.clear()
    assert world.touched_count == 0
    assert world.bounds is None
    assert world.state_counts() == {}
    assert world.state_count == 2


def test_reset_clears_rules_too():
    world = World(LR)
    world.get_cell(0, 0)
    world.reset()
    assert world.touched_count == 0
    assert world.state_count == 0


def test_bounds_padded():
    world = World(LR)
    world.get_cell(0, 0)
    world.get_cell(4, 6)
    assert world.bounds_padded(2) == (-2, -2, 6, 8)
    assert World(LR).bounds_padded() is None


# ---- viewport query --------------------------------------------------------
def test_cells_in_is_inclusive():
    world = World(LR)
    for x in range(5):
        world.get_cell(x, 0)
    inside = world.cells_in((1, 0, 3, 0))
    assert sorted(c.pos_x for c in inside) == [1, 2, 3]


def test_cells_in_empty_rect():
    world = World(LR)
    world.get_cell(0, 0)
    assert world.cells_in((10, 10, 20, 20)) == []


# ---- the change journal ----------------------------------------------------
def test_step_cell_records_the_changed_position():
    world = World(LR)
    world.step_cell(world.get_cell(3, 4))
    assert world.take_dirty() == {(3, 4)}


def test_take_dirty_empties_the_journal():
    """The renderer drains it, so a pass never repaints yesterday's cells."""
    world = World(LR)
    world.step_cell(world.get_cell(0, 0))
    world.take_dirty()
    assert world.take_dirty() == set()


def test_several_visits_to_one_cell_are_one_entry():
    world = World([RULE_BY_SYMBOL[s] for s in "LRS"])
    cell = world.get_cell(1, 1)
    for _ in range(3):
        world.step_cell(cell)
    assert world.take_dirty() == {(1, 1)}


def test_creating_a_blank_cell_is_not_a_change():
    """A cell born in state 0 shows nothing, so there is nothing to repaint."""
    world = World(LR)
    world.get_cell(7, 8)
    assert world.take_dirty() == set()


def test_clear_drops_the_journal():
    """A wiped world must not leave the renderer chasing dead positions."""
    world = World(LR)
    world.step_cell(world.get_cell(0, 0))
    world.clear()
    assert world.take_dirty() == set()


def test_the_journal_costs_nothing_per_untouched_cell():
    """The whole point: a tick reports what moved, not how big the world is."""
    world = World(LR)
    for x in range(2_000):
        world.get_cell(x, 0)
    world.step_cell(world.get_cell(999, 0))
    dirty = world.take_dirty()
    assert dirty == {(999, 0)}

