"""Every preset must load, run, and say what it actually did.

presets.py makes falsifiable claims ("unbounded", "trapped forever"), and each
preset pairs a rule string with a visitor whose grammar rejects other strings. A
preset that drifts away from its grammar would fail at runtime in the GUI, which
is a bad way to discover it, so parse every preset against its own visitor here.

The runtime tests deliberately run fewer steps than the notes quote. The notes
cite 20k and 100k-step measurements from tools/measure_rules.py; re-measuring
those in the suite would make the test suite as slow as the simulation. What the
suite checks instead is the *shape* of each claim: bounded presets stay bounded,
unbounded ones grow, and every preset's visitor really accepts its string.

Two claims written into the notes turned out to be false when measured this way
(LRU was not the only bounded preset; RLRL does not visit the same cells as LR),
which is the entire reason the suite classifies rather than hand-lists.
"""

from __future__ import annotations

import pytest

from model.ants import DIRECTION_NAMES
from model.langton_model import LangtonAntModel
from model.presets import (
    ALL_VISITOR_NAMES,
    PRESET_BY_KEY,
    PRESETS,
    AntPlacement,
    Preset,
    get_preset,
    presets_for_visitor,
    visitor_label,
)
from model.rule_parser import is_valid_rule_string


def _painted(model: LangtonAntModel) -> int:
    """Cells currently showing a non-zero state.

    Distinct from touched_count, which counts cells ever visited. Both matter:
    touched and painted are the two cell numbers the stats panel shows, and they
    differ as soon as a ruleset has more than two states (a 4-state cell returns
    to 0 every fourth visit).
    """
    return sum(count for state, count in model.world.state_counts().items() if state)


def _signature(model: LangtonAntModel) -> tuple:
    """The ant's position and facing plus what every touched cell holds.

    The whole world state, so a claimed cycle period cannot be an artefact of
    comparing sorted state counts: two different cells with matching counts
    would otherwise look identical.
    """
    ant = model.ants[0]
    return (
        ant.pos,
        ant.direction,
        tuple(sorted((c.pos_x, c.pos_y, c.state) for c in model.world.touched_cells)),
    )


def test_preset_keys_are_unique_and_lookup_works() -> None:
    assert len(PRESET_BY_KEY) == len(PRESETS)
    for preset in PRESETS:
        assert get_preset(preset.key) is preset


def test_unknown_preset_names_a_the_alternatives() -> None:
    with pytest.raises(KeyError) as excinfo:
        get_preset("nope")
    assert "langton" in str(excinfo.value)


@pytest.mark.parametrize("preset", PRESETS, ids=lambda p: p.key)
def test_each_preset_rule_string_satisfies_its_own_grammar(preset: Preset) -> None:
    """The central invariant: a preset is only valid for its paired visitor.

    RL, RLR and friends are rejected by NormalAntHeadVisitor (exactly 2 rules),
    which is why those presets name a ColorAnt. If somebody "simplifies" a
    preset by dropping its visitor_name, this fails.
    """
    assert preset.visitor_name in ALL_VISITOR_NAMES
    assert is_valid_rule_string(preset.rule_string, preset.visitor_name), (
        f"{preset.key}: {preset.rule_string!r} is not valid for "
        f"{preset.visitor_name}"
    )
    assert preset.is_valid()


@pytest.mark.parametrize("preset", PRESETS, ids=lambda p: p.key)
def test_preset_rule_string_length_is_the_state_count(preset: Preset) -> None:
    assert preset.states == len(preset.rule_string)
    assert preset.states >= 2, "one state means the ant can never change the cell"


@pytest.mark.parametrize("preset", PRESETS, ids=lambda p: p.key)
def test_preset_ants_are_placeable(preset: Preset) -> None:
    assert preset.ants, f"{preset.key} would load an empty world"
    for placement in preset.ants:
        assert 0 <= placement.direction < len(DIRECTION_NAMES)
        assert placement.direction_name == DIRECTION_NAMES[placement.direction]


@pytest.mark.parametrize("preset", PRESETS, ids=lambda p: p.key)
def test_each_preset_loads_and_runs_in_the_model(preset: Preset) -> None:
    """Loading = set visitor, set rules, place ants. Then 50 ticks, no crash."""
    model = LangtonAntModel(preset.visitor_name)
    model.set_rule_string(preset.rule_string)
    for placement in preset.ants:
        model.add_ant(placement.x, placement.y, placement.direction)

    assert model.rule_string == preset.rule_string
    assert model.ant_count == preset.ant_count

    model.step(50)
    assert model.step_count == 50
    assert model.world.touched_count > 0
    assert model.stats.total_moves == 50 * preset.ant_count


@pytest.mark.parametrize("preset", PRESETS, ids=lambda p: p.key)
def test_preset_note_is_specific_enough_to_be_checkable(preset: Preset) -> None:
    """A note like "interesting pattern" is worthless.

    The notes exist to be falsifiable, so each must name a step count that the
    measurement tool actually reports.
    """
    assert len(preset.note) > 40
    assert any(str(n) in preset.note for n in (2_000, 20_000, 100_000, "2k", "20k", "100k"))


class TestBoundedClaims:
    """The notes' strongest claims, checked directly.

    These are cheap (a few thousand steps) and they are the claims most likely
    to rot if a rule or convention changes.
    """

    def test_rrr_walks_a_four_cell_loop_forever(self) -> None:
        model = LangtonAntModel("ColorAntHeadVisitor")
        model.set_rule_string("RRR")
        model.add_ant(0, 0)
        model.step(5_000)
        assert model.world.touched_count == 4

    def test_lru_is_trapped_between_2k_and_20k_steps(self) -> None:
        model = LangtonAntModel("UTurnAntHeadVisitor")
        model.set_rule_string("LRU")
        model.add_ant(0, 0)
        model.step(2_000)
        assert model.world.touched_count == 10
        bounds_a = model.world.bounds
        model.step(18_000)
        assert model.world.bounds == bounds_a
        # Unlike RRR it has not settled into a loop: the painted count keeps
        # moving, which is why the canvas still looks alive on this preset.
        assert _painted(model) in (4, 6, 8)

    def test_lln_is_locked_in_a_twelve_step_loop(self) -> None:
        """The stay_trap note: a 2x2 block forever, and the loop really is 12."""
        model = LangtonAntModel("ColorAntHeadVisitor")
        model.set_rule_string("LLN")
        model.add_ant(0, 0)
        model.step(2_000)

        assert model.world.touched_count == 4
        assert _painted(model) == 4
        assert model.world.bounds == (-1, 0, 0, 1)          # a 2x2 span

        before = _signature(model)
        model.step(12)
        assert _signature(model) == before

    def test_lrsn_keeps_a_three_wide_lane_one_row_per_ten_steps(self) -> None:
        """The stay_lane note, at the two checkpoints it quotes.

        The drift is exact at 2k and 20k even though the ant oscillates by a
        cell or two inside short windows, so the endpoints are pinned rather
        than a slice that happens to look tidy.
        """
        model = LangtonAntModel("StraightAntHeadVisitor")
        model.set_rule_string("LRSN")
        model.add_ant(0, 0)
        model.step(2_000)

        min_x, _, max_x, _ = model.world.bounds
        assert max_x - min_x + 1 == 3                    # the lane's width
        assert model.ants[0].pos_y == -200

        model.step(18_000)

        assert model.ants[0].pos_y == -2_000
        assert model.world.touched_count == 6_002
        assert model.world.painted_count == model.world.touched_count

    def test_exactly_three_presets_are_bounded_by_20k_steps(self) -> None:
        """Classify every preset by whether it is still growing at 20k steps.

        The assertion is on the *set* of bounded presets, not on one of them.
        An earlier version claimed LRU was "the only preset that never grows",
        which measuring disproved -- RRR's always-right turn is bounded too, and
        so is stay_trap, where a stay rule closes a 12-step loop that the two Ls
        alone would never close. A superlative that was not checked is exactly
        the kind of claim this file is supposed to prevent, so the test now pins
        the whole partition.
        """
        bounded: list[str] = []
        growing: list[str] = []
        for preset in PRESETS:
            model = _run_preset(preset.key, 2_000)
            before = model.world.bounds
            model.step(18_000)
            (growing if model.world.bounds != before else bounded).append(preset.key)

        assert sorted(bounded) == ["rrr", "stay_trap", "uturn_lru"]
        assert set(growing) == {p.key for p in PRESETS} - set(bounded)
        for key in growing:
            assert get_preset(key).note, f"{key} needs a note describing its growth"

    def test_langton_highway_repeats_every_104_steps_and_shifts_by_two(self) -> None:
        """The claim in the langton note, re-measured rather than quoted.

        Period, shift vector and heading are jointly determined by the turn
        table, the cycle order and the direction convention, so reproducing all
        three after 10k steps cannot happen by accident.

        22 is *touched* cells per period, not painted. Painted oscillates
        because the highway's tail keeps cycling back through state 0, so a
        painted delta is the wrong quantity to assert on -- an earlier draft
        claimed 12 and only passed by luck of where the sample landed.
        """
        model = LangtonAntModel("NormalAntHeadVisitor")
        model.set_rule_string("LR")
        model.add_ant(0, 0)
        model.step(10_000)
        ant = model.ants[0]

        for _ in range(4):
            touched_before = model.world.touched_count
            start = ant.pos
            facing_before = ant.direction_name
            model.step(104)
            assert (ant.pos_x - start[0], ant.pos_y - start[1]) == (2, 2)
            assert ant.direction_name == facing_before
            assert model.world.touched_count - touched_before == 22

    def test_rlrl_is_langton_reflected_in_the_y_axis(self) -> None:
        """A 4-state colour ant can encode the same automaton as plain LR.

        RLRL's visited set is exactly {(-x, y)} of LR's at every step count
        checked, and its highway shifts (-2, +2) instead of (+2, +2). Worth
        pinning because it is the clearest demonstration that a visitor changes
        the *interpretation* of a rule string, not the geometry: identical cell
        counts, mirrored output.
        """
        for steps in (100, 1_000, 2_000):
            plain = _run_preset_rule("NormalAntHeadVisitor", "LR", steps)
            mirrored = _run_preset_rule("ColorAntHeadVisitor", "RLRL", steps)
            assert set(mirrored.world.touched_positions) == {
                (-x, y) for x, y in plain.world.touched_positions
            }, f"diverged at {steps} steps"

    def test_four_corners_growth_is_square_because_the_facing_differs(self) -> None:
        """Same cell, four facings -> a square. Same cell, one facing -> not."""
        spread = _run_preset("four_corners", 2_000).world.bounds
        min_x, min_y, max_x, max_y = spread
        assert (max_x - min_x) == (max_y - min_y)
        assert min_x < 0 < max_x and min_y < 0 < max_y

        same_facing = LangtonAntModel("NormalAntHeadVisitor")
        same_facing.set_rule_string("LR")
        for _ in range(4):
            same_facing.add_ant(0, 0, 0)
        same_facing.step(2_000)
        assert _is_square(same_facing.world.bounds) is False


def _is_square(bounds) -> bool:
    if bounds is None:
        return False
    min_x, min_y, max_x, max_y = bounds
    return (max_x - min_x) == (max_y - min_y)


class TestFilledBoxClaims:
    """The "filled box" note, re-measured rather than quoted.

    Two claims are worth pinning: that the span stays square, and that the box
    fills instead of leaving holes behind it. The second is what separates it
    from the `rrll` "Slow box" preset, which grows a ring-shaped footprint that
    is mostly empty -- a span comparison alone would not tell them apart.
    """

    def test_span_is_square_and_stays_fully_packed(self) -> None:
        model = _run_preset_rule("ColorAntHeadVisitor", "LRRRRRLLR", 2_000)
        assert _is_square(model.world.bounds)
        assert _fill_fraction(model) > 0.9

        model.step(18_000)
        assert _is_square(model.world.bounds), "filled_box stopped growing square"
        assert _fill_fraction(model) > 0.9

    def test_it_grows_so_it_belongs_with_the_unbounded_presets(self) -> None:
        """Cheap guard on the label: 'filled' must not mean 'halted'."""
        model = _run_preset("filled_box", 2_000)
        before = model.world.bounds
        model.step(18_000)
        assert model.world.bounds != before


def _fill_fraction(model: LangtonAntModel) -> float:
    """Touched cells / bounding-square area. 1.0 means no holes were left."""
    min_x, min_y, max_x, max_y = model.world.bounds
    return model.world.touched_count / ((max_x - min_x + 1) * (max_y - min_y + 1))



def _run_preset_rule(visitor_name: str, rule_string: str, steps: int) -> LangtonAntModel:
    model = LangtonAntModel(visitor_name)
    model.set_rule_string(rule_string)
    model.add_ant(0, 0)
    model.step(steps)
    return model


def _run_preset(key: str, steps: int) -> LangtonAntModel:
    preset = get_preset(key)
    model = LangtonAntModel(preset.visitor_name)
    model.set_rule_string(preset.rule_string)
    for placement in preset.ants:
        model.add_ant(placement.x, placement.y, placement.direction)
    model.step(steps)
    return model


class TestPlacementAndFiltering:
    def test_default_placement_is_one_ant_facing_up(self) -> None:
        preset = Preset(key="x", label="x", visitor_name="LR", rule_string="LR")
        assert preset.ants == (AntPlacement(),)
        assert preset.ant_count == 1
        assert preset.ants[0].direction_name == "up"

    def test_four_corners_ants_are_four_distinct_facings(self) -> None:
        """The symmetry claim depends entirely on this, so pin it."""
        preset = get_preset("four_corners")
        assert {p.direction for p in preset.ants} == set(range(len(DIRECTION_NAMES)))
        assert {(p.x, p.y) for p in preset.ants} == {(0, 0)}

    def test_visitor_label_strips_the_suffix(self) -> None:
        assert visitor_label("NormalAntHeadVisitor") == "Normal"
        assert visitor_label("UTurnAntHeadVisitor") == "UTurn"
        # Anything unrecognised passes through rather than raising, so a display
        # helper can never be the thing that breaks a panel.
        assert visitor_label("SomethingElse") == "SomethingElse"

    def test_all_visitor_names_matches_the_registry(self) -> None:
        from model.visitors import VISITOR_TYPES

        assert set(ALL_VISITOR_NAMES) == set(VISITOR_TYPES)

    def test_presets_for_visitor_groups_by_grammar(self) -> None:
        normals = presets_for_visitor("NormalAntHeadVisitor")
        assert {p.key for p in normals} == {"langton", "four_corners"}
        for preset in normals:
            assert len(preset.rule_string) == 2

        # A preset listed under one visitor must not appear under another.
        every = [p.key for name in ALL_VISITOR_NAMES for p in presets_for_visitor(name)]
        assert len(every) == len(set(every)) == len(PRESETS)

    def test_presets_for_unknown_visitor_raises(self) -> None:
        with pytest.raises(KeyError):
            presets_for_visitor("NopeAntHeadVisitor")
