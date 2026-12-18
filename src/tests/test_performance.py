"""Performance guards.

These are regression tests, not benchmarks: the bounds are deliberately loose
(enough headroom to pass on a slow laptop) so they catch an accidental O(n^2)
or a runaway loop rather than measuring fine differences.
"""

from __future__ import annotations

import time

import pytest

from model.langton_model import LangtonAntModel

NORMAL = "NormalAntHeadVisitor"
COLOR = "ColorAntHeadVisitor"
STRAIGHT = "StraightAntHeadVisitor"


def elapsed_seconds(runs: callable) -> float:
    start = time.perf_counter()
    runs()
    return time.perf_counter() - start


@pytest.mark.parametrize("steps", [1_000, 10_000])
def test_ten_thousand_steps_is_fast(steps):
    """Phase 1 definition of done: 10k steps of the 2-colour rule is quick."""
    model = LangtonAntModel(NORMAL)
    model.add_ant(0, 0)
    taken = elapsed_seconds(lambda: model.step(steps))
    assert taken < 2.0, f"{steps} steps took {taken:.3f}s"


def test_many_ant_steps_are_linear_in_ant_count():
    """Doubling the ant count should not more than roughly double the work.

    Catches a change that makes tick() rescan the whole cell map per ant.
    """
    def run(ant_count: int) -> float:
        model = LangtonAntModel(NORMAL)
        for i in range(ant_count):
            model.add_ant(i * 10, 0)
        return elapsed_seconds(lambda: model.step(500))

    small = run(8)
    large = run(64)
    assert large < small * 12 + 0.05, f"8 ants: {small:.4f}s, 64 ants: {large:.4f}s"


def test_unbounded_state_count_scales():
    """A 32-state rule string must stay usable; states is decision-3 unbounded."""
    model = LangtonAntModel(COLOR)
    model.set_rule_string("LR" * 16)
    model.add_ant(0, 0)
    assert model.world.state_count == 32
    taken = elapsed_seconds(lambda: model.step(10_000))
    assert taken < 2.0, f"32-state run took {taken:.3f}s"


def test_bounds_query_stays_o_one():
    """bounds is tracked incrementally, so fit-to-camera must not rescan."""
    model = LangtonAntModel(NORMAL)
    model.add_ant(0, 0)
    model.step(5_000)
    taken = elapsed_seconds(lambda: [model.world.bounds for _ in range(1000)])
    assert taken < 0.05


def test_viewport_query_is_bounded_by_touched_cells():
    """cells_in scans touched cells, so a huge rect costs the same as a small one."""
    model = LangtonAntModel(NORMAL)
    model.add_ant(0, 0)
    model.step(2_000)
    touched = model.world.touched_count

    def query_small() -> None:
        for _ in range(20):
            model.world.cells_in((-50, -50, 50, 50))

    def query_huge() -> None:
        for _ in range(20):
            model.world.cells_in((-10**7, -10**7, 10**7, 10**7))

    small = elapsed_seconds(query_small)
    huge = elapsed_seconds(query_huge)
    assert huge < small * 3 + 0.01
    assert len(model.world.cells_in((-10**7, -10**7, 10**7, 10**7))) == touched


def test_memory_grows_only_with_touched_cells():
    """The grid is unbounded but storage is sparse: a long walk stays small."""
    model = LangtonAntModel(STRAIGHT)
    model.set_rule_string("SSSSSLL")
    model.add_ant(0, 0)
    model.step(3_000)
    # Straight-line walking should touch roughly one new cell per step at most.
    assert model.world.touched_count <= 3_001
    assert model.world.touched_count == len(list(model.world.touched_cells))
