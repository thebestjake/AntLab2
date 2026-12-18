"""Tests for LangtonAntModel: ticking, placements, resets, notifications.

Includes the known-good opening moves of the classic Langton's ant, which is
the regression guard for the whole model layer.
"""

from __future__ import annotations

import pytest

from model.ants import UP, ColorAntHead, StraightAntHead
from model.heat_range import HeatRangeError
from model.langton_model import LangtonAntModel
from model.rules import RULE_BY_SYMBOL, RuleError
from utility.observer import Changed, ObserverRecorder
from utility.palette import (
    DEFAULT_BLANK_COLOR,
    state_palette,
)
from utility.palette import ant_color as ant_palette_color

NORMAL = "NormalAntHeadVisitor"
COLOR = "ColorAntHeadVisitor"
STRAIGHT = "StraightAntHeadVisitor"
UTURN = "UTurnAntHeadVisitor"


@pytest.fixture
def model():
    """Normal ant, "LR" rules, one ant at the origin facing up."""
    m = LangtonAntModel(NORMAL)
    m.add_ant(0, 0)
    return m


# ---- the classic trace ---------------------------------------------------
def test_classic_langton_opening_positions(model):
    """The ant's position after each tick: origin, L/R rule, facing up.

    The convention is that the left/right ant turns left on a blank cell,
    which is the mirror image of the more common white->right convention; the
    patterns produced are identical up to reflection.
    """
    expected = [
        (-1, 0), (-1, 1), (0, 1), (0, 0), (1, 0), (1, -1),
        (0, -1), (0, 0), (1, 0), (1, 1), (2, 1), (2, 0),
    ]
    for index, expected_pos in enumerate(expected):
        model.tick()
        assert model.ants[0].pos == expected_pos, f"after tick {index + 1}"


def test_classic_langton_cell_states_after_six(model):
    """After 6 ticks: 5 touched cells, 4 of them in state 1."""
    model.step(6)
    assert model.world.touched_count == 5
    assert model.world.state_counts() == {1: 4, 0: 1}
    assert sum(model.world.state_counts().values()) == model.world.touched_count


def test_return_to_origin_sees_flipped_cell(model):
    """The ant must meet a state-1 cell and turn right, proving states persist.

    The classic L/R ant returns to its start after 4 ticks, where the origin
    cell is now state 1, so the 5th tick applies the state-1 rule.
    """
    model.step(4)
    assert model.ants[0].pos == (0, 0)
    assert model.world.peek_cell(0, 0).state == 1
    assert model.stats.ant_rows()[0][2] == {"L": 4}

    model.tick()
    assert model.world.peek_cell(0, 0).state == 0       # second flip -> blank
    assert model.world.peek_cell(0, 0).visit_count == 2
    assert model.stats.ant_rows()[0][2] == {"L": 4, "R": 1}


# ---- stepping ------------------------------------------------------------
def test_step_runs_n_ticks_and_reports_count(model):
    assert model.step(5) == 5
    assert model.step_count == 5


def test_step_zero_and_negative_are_no_ops(model):
    for count in (0, -1, -100):
        assert model.step(count) == 0
    assert model.step_count == 0
    assert model.world.touched_count == 0


def test_step_one_is_default(model):
    model.step()
    assert model.step_count == 1


def test_tick_without_ants_does_nothing(model):
    model.clear_ants()
    model.tick()
    assert model.world.touched_count == 0
    assert model.step_count == 1        # the step still advances


def test_multiple_ants_all_move_each_tick():
    m = LangtonAntModel(NORMAL)
    m.add_ant(0, 0)
    m.add_ant(10, 10)
    m.tick()
    assert {a.pos for a in m.ants} == {(-1, 0), (9, 10)}
    assert m.world.touched_count == 2


def test_ants_may_share_a_cell_and_see_each_others_changes():
    """Phase-through: no collision logic, no errors.

    Two ants stacked on one cell step in list order, so the second one sees the
    state the first one just wrote. That order-dependence is the documented,
    accepted cost of letting ants share a cell rather than interact.
    """
    m = LangtonAntModel(NORMAL)
    m.add_ant(0, 0)
    m.add_ant(0, 0)

    m.tick()
    # Ant A saw state 0 and turned left; ant B then saw state 1 and turned
    # right, so they leave the shared cell in different directions.
    assert [a.pos for a in m.ants] == [(-1, 0), (1, 0)]
    assert m.world.touched_count == 1
    assert m.world.peek_cell(0, 0).visit_count == 2
    assert m.world.peek_cell(0, 0).state == 0

    m.step(2)
    assert m.world.touched_count == 5
    assert sum(m.world.state_counts().values()) == m.world.touched_count


def test_long_run_terminates_and_scales():
    """10k steps must complete; guards against a runaway loop in _step."""
    m = LangtonAntModel(NORMAL)
    m.add_ant(0, 0)
    m.step(10_000)
    assert m.step_count == 10_000
    assert m.world.touched_count > 100
    assert sum(m.world.state_counts().values()) == m.world.touched_count


# ---- placements ----------------------------------------------------------
def test_add_ant_assigns_sequential_ids_and_labels():
    m = LangtonAntModel(NORMAL)
    a = m.add_ant(0, 0)
    b = m.add_ant(1, 1)
    assert (a.ant_id, b.ant_id) == (0, 1)
    assert a.label == "NormalAntHead #0"
    assert b.label == "NormalAntHead #1"
    assert m.ant_count == 2


def test_add_ant_uses_the_current_ant_type():
    m = LangtonAntModel(COLOR)
    assert isinstance(m.add_ant(0, 0), ColorAntHead)
    m.set_visitor_type(STRAIGHT)
    assert isinstance(m.add_ant(1, 1), StraightAntHead)


def test_add_ant_rejects_non_integer_coords():
    m = LangtonAntModel(NORMAL)
    with pytest.raises(ValueError):
        m.add_ant(0.5, 0)
    with pytest.raises(ValueError):
        m.add_ant(0, None)


def test_ants_property_is_a_copy(model):
    snapshot = model.ants
    snapshot.clear()
    assert model.ant_count == 1


def test_negative_start_coordinates_work():
    m = LangtonAntModel(NORMAL)
    ant = m.add_ant(-5000, -5000)
    m.step(10)
    assert m.world.bounds[0] <= -5000
    ant.reset_to_start()
    assert ant.pos == (-5000, -5000)


# ---- rules ---------------------------------------------------------------
def test_default_rule_string_is_installed_on_construction():
    from model.rules import DEFAULT_RULE_STRINGS

    for visitor_name, default in DEFAULT_RULE_STRINGS.items():
        m = LangtonAntModel(visitor_name)
        assert m.rule_string == default
        assert m.world.state_count == len(default)


def test_set_rule_string_updates_state_count():
    m = LangtonAntModel(COLOR)
    m.set_rule_string("LRLR")
    assert m.world.state_count == 4
    assert m.rule_string == "LRLR"


def test_set_rules_resets_the_world(model):
    model.step(6)
    assert model.world.touched_count > 0
    model.set_rule_string("RL")
    assert model.world.touched_count == 0
    assert model.step_count == 0
    assert model.world.state_count == 2


def test_set_rules_resets_ant_positions(model):
    model.step(6)
    assert model.ants[0].pos != (0, 0)
    model.set_rule_string("LR")
    assert model.ants[0].pos == (0, 0)
    assert model.ants[0].direction == UP


def test_invalid_rule_string_leaves_world_untouched(model):
    """The toast path: controller catches RuleError, model state must not change."""
    model.step(6)
    touched = model.world.touched_count
    with pytest.raises(RuleError):
        model.set_rule_string("LRS")          # S is invalid for the normal ant
    assert model.world.touched_count == touched
    assert model.rule_string == "LR"


def test_shrinking_ruleset_does_not_leave_stale_states():
    """A 6-state world replaced by 2 states must not carry state 4 cells."""
    m = LangtonAntModel(COLOR)
    m.set_rule_string("LRLRLR")
    m.add_ant(0, 0)
    m.step(50)
    assert max(m.world.state_counts()) > 1

    m.set_rule_string("LR")
    assert m.world.state_counts() == {}
    m.step(20)
    assert max(m.world.state_counts()) <= 1


# ---- the stay rule (N) ---------------------------------------------------
def test_an_all_stay_ruleset_never_moves_the_ant():
    """End to end: "NNN" cycles one cell through three states and stops there.

    Every rule in the ruleset is a stay, so nothing spreads: one touched cell,
    the ant at its placement for the whole run, and the state back where it
    started after a whole number of cycles. This is the degenerate case the
    grammar still allows, so it is worth pinning rather than discovering.
    """
    m = LangtonAntModel(STRAIGHT)
    m.set_rule_string("NNN")
    m.add_ant(0, 0)
    m.step(12)

    assert m.step_count == 12
    assert m.world.touched_count == 1
    assert m.ants[0].pos == (0, 0)
    assert m.world.state_counts() == {0: 1}        # 12 increments mod 3
    assert m.world.painted_count == 0
    assert m.stats.moves_by_symbol == {"N": 12}


def test_stay_pauses_the_ant_mid_loop_while_the_others_still_move_it():
    """"LN" on the colour ant: four L steps walk a square, the fifth tick is an N.

    Traced by hand rather than asserted loosely -- the ant returns to the origin
    facing up on tick 5, where the cell is state 1, so N must leave it there.
    """
    m = LangtonAntModel(COLOR)
    m.set_rule_string("LN")
    m.add_ant(0, 0)
    m.step(4)

    assert m.ants[0].pos == (0, 0)            # back home, still facing up
    assert m.world.peek_cell(0, 0).state == 1

    m.tick()                                  # state 1 -> N
    assert m.ants[0].pos == (0, 0)
    assert m.ants[0].direction == UP
    assert m.world.peek_cell(0, 0).state == 0
    assert m.world.touched_count == 4
    assert m.stats.moves_by_symbol == {"L": 4, "N": 1}


def test_normal_ant_rejects_the_stay_symbol(model):
    """Same toast path as any other illegal symbol; the world is untouched."""
    model.step(6)
    touched = model.world.touched_count
    with pytest.raises(RuleError):
        model.set_rule_string("LRN")
    assert model.world.touched_count == touched
    assert model.rule_string == "LR"



# ---- visitor switching ---------------------------------------------------
def test_set_visitor_type_converts_ants_in_place():
    m = LangtonAntModel(NORMAL)
    ant = m.add_ant(3, 4)
    m.step(3)
    moved = ant.pos

    m.set_visitor_type(STRAIGHT)
    assert isinstance(m.ants[0], StraightAntHead)
    assert m.ants[0].pos == moved
    assert m.ants[0].start_x == 3 and m.ants[0].start_y == 4
    assert m.ants[0].ant_id == ant.ant_id
    assert m.visitor_name == STRAIGHT


def test_set_visitor_type_updates_the_grammar():
    m = LangtonAntModel(NORMAL)
    with pytest.raises(RuleError):
        m.set_rule_string("LRS")
    m.set_visitor_type(STRAIGHT)
    m.set_rule_string("LRS")             # valid after the switch
    assert m.world.state_count == 3


def test_set_visitor_type_to_same_type_is_a_no_op():
    m = LangtonAntModel(NORMAL)
    visitor_before = m.visitor
    m.set_visitor_type(NORMAL)
    assert m.visitor is visitor_before


def test_mismatched_visitor_and_ant_raises(model):
    """Manual pairing bug: the visitor itself is the guard."""
    from model.visitors import StraightAntHeadVisitor

    model.add_ant = lambda *a, **k: None
    wrong = StraightAntHeadVisitor(model.world)
    with pytest.raises(TypeError):
        model.dispatch_ant_head_visitor(wrong, 1)


def test_dispatch_with_matching_visitor_works():
    m = LangtonAntModel(STRAIGHT)
    m.add_ant(0, 0)
    m.dispatch_ant_head_visitor(m.visitor, 4)
    assert m.world.touched_count == 4
    assert m.step_count == 0                 # dispatch does not touch stats


# ---- resets --------------------------------------------------------------
def test_reset_ants_wipes_cells_keeps_rules(model):
    model.step(6)
    model.reset_ants()
    assert model.world.touched_count == 0
    assert model.world.state_count == 2
    assert model.ants[0].pos == (0, 0)
    assert model.step_count == 0


def test_reset_everything_clears_rules_and_ants(model):
    model.step(6)
    model.reset()
    assert model.world.touched_count == 0
    assert model.world.state_count == 0
    assert model.ant_count == 0
    assert model.step_count == 0


def test_clear_ants_removes_only_ants(model):
    model.step(6)
    model.clear_ants()
    assert model.ant_count == 0
    assert model.world.state_count == 2


# ---- stats ---------------------------------------------------------------
def test_stats_count_moves_per_ant(model):
    model.step(6)
    rows = model.stats.ant_rows()
    assert len(rows) == 1
    ant_id, total, by_symbol = rows[0]
    assert ant_id == 0
    assert total == 6
    assert sum(by_symbol.values()) == 6
    assert by_symbol["L"] == 5 and by_symbol["R"] == 1


def test_stats_track_each_ant_separately():
    m = LangtonAntModel(NORMAL)
    m.add_ant(0, 0)
    m.add_ant(5, 5)
    m.step(4)
    assert [total for _, total, _ in m.stats.ant_rows()] == [4, 4]


def test_stats_reset_with_the_world(model):
    model.step(6)
    assert model.stats.total_moves == 6
    model.reset_ants()
    assert model.stats.total_moves == 0
    assert model.stats.step == 0
    # The ant is still registered so the stats panel keeps its row at zero.
    assert [total for _, total, _ in model.stats.ant_rows()] == [0]


# ---- notifications -------------------------------------------------------
def test_tick_notifies_observers():
    m = LangtonAntModel(NORMAL)
    recorder = ObserverRecorder()
    m.subject.register(recorder.observer())
    m.add_ant(0, 0)
    m.tick()
    assert recorder.whats() == [Changed.ANTS_CHANGED, Changed.TICKED]
    assert recorder.received[-1].step == 1


def test_rule_change_notifies_rules_changed():
    m = LangtonAntModel(COLOR)
    recorder = ObserverRecorder()
    m.subject.register(recorder.observer())
    m.set_rule_string("LRL")
    assert recorder.whats() == [Changed.RULES_CHANGED]


def test_reset_notifies(model):
    recorder = ObserverRecorder()
    model.subject.register(recorder.observer())
    model.reset()
    assert recorder.whats() == [Changed.RULES_CHANGED]


def test_invalid_rule_notifies_nothing(model):
    recorder = ObserverRecorder()
    model.subject.register(recorder.observer())
    with pytest.raises(RuleError):
        model.set_rule_string("nope")
    assert recorder.whats() == []


def test_register_tick_observer_helper():
    m = LangtonAntModel(NORMAL)
    seen: list[Changed] = []
    m.register_tick_observer(lambda n: seen.append(n.what))
    m.add_ant(0, 0)
    m.step(2)
    assert seen == [Changed.ANTS_CHANGED, Changed.TICKED, Changed.TICKED]


# ---- per-state colour overrides -------------------------------------------
class TestColorOverrides:
    """The model remembers a user's colour for a state, and says so politely.

    State colours are derived from the ruleset's length (``utility.palette``), so
    the only thing a picked colour can be is an *override* on top of that ramp.
    The two properties worth pinning are that an override outlives everything the
    user does to the world except shrink the ruleset past it -- and that it never,
    ever resets that world, which is exactly why ``COLORS_CHANGED`` is a separate
    member of ``Changed`` in the first place.
    """

    def test_an_override_replaces_the_derived_ramp(self) -> None:
        m = LangtonAntModel(NORMAL)
        assert m.color_palette() == state_palette(2)

        assert m.set_cell_color(1, "#ff0000") is True
        assert m.cell_color(1) == "#ff0000"
        assert m.color_palette() == ("#ff0000",)

    def test_an_override_notifies_colors_changed_and_nothing_else(self) -> None:
        """The reset boundary: a colour change is display-only, by enum."""
        m = LangtonAntModel(NORMAL)
        recorder = ObserverRecorder()
        m.subject.register(recorder.observer())

        m.set_cell_color(1, "#00ff00")

        assert recorder.whats() == [Changed.COLORS_CHANGED]
        assert Changed.RULES_CHANGED not in recorder.whats()

    def test_an_override_never_moves_the_step_counter_or_the_cells(self) -> None:
        m = LangtonAntModel(NORMAL)
        m.add_ant(0, 0)
        m.step(6)
        touched = m.world.touched_count

        m.set_cell_color(1, "#123456")

        assert m.step_count == 6
        assert m.world.touched_count == touched

    def test_an_override_survives_a_ruleset_change_that_keeps_the_state(self) -> None:
        """LR -> LRL keeps state 1, so the colour the user picked for it stays.

        Losing a custom colour every time the rule box is edited is the failure
        this whole feature exists to prevent.
        """
        m = LangtonAntModel(COLOR)
        m.set_rule_string("LR")
        m.set_cell_color(1, "#ff0000")
        m.set_rule_string("LRL")

        assert m.cell_color(1) == "#ff0000"
        # State 2 is new, so it gets the derived colour for a 3-state ramp.
        assert m.cell_color(2) == state_palette(3)[1]

    def test_an_override_is_dropped_when_its_state_stops_existing(self) -> None:
        """LRL -> LR removes state 2, and with it the colour picked for it.

        Keeping it would resurrect the colour if the ruleset grew again, which
        would look like the picker remembering colours it was never given.
        """
        m = LangtonAntModel(COLOR)
        m.set_rule_string("LRL")
        m.set_cell_color(2, "#00ff00")
        m.set_rule_string("LR")

        assert 2 not in m.color_overrides()
        assert m.cell_color(2) == ""
        # State 1 was never overridden, so the 2-state ramp is still fully derived.
        assert m.color_palette() == state_palette(2)

    def test_an_override_survives_clear_and_a_preset_style_reload(self) -> None:
        """Clear wipes cells, not colours; a reload wipes rules then reinstalls."""
        m = LangtonAntModel(COLOR)
        m.set_rule_string("LRL")
        m.set_cell_color(2, "#00ff00")
        m.add_ant(0, 0)
        m.step(4)

        m.clear_ants()
        m.world.clear()
        assert m.cell_color(2) == "#00ff00"

        m.reset()  # the reset-world action: rules gone, overrides waiting
        m.set_rule_string("LRL")
        assert m.cell_color(2) == "#00ff00"

    def test_reset_color_overrides_restores_the_derived_ramp(self) -> None:
        m = LangtonAntModel(COLOR)
        m.set_rule_string("LRL")
        m.set_cell_color(1, "#ff0000")
        m.set_cell_color(2, "#00ff00")

        m.reset_color_overrides()

        assert m.color_overrides() == {}
        assert m.color_palette() == state_palette(3)

    def test_reset_color_overrides_with_nothing_to_reset_says_nothing(self) -> None:
        m = LangtonAntModel(NORMAL)
        recorder = ObserverRecorder()
        m.subject.register(recorder.observer())

        m.reset_color_overrides()

        assert recorder.whats() == []

    @pytest.mark.parametrize("state", [0, -1, 2, 99])
    def test_a_state_the_world_cannot_hold_is_refused_quietly(self, state: int) -> None:
        """State 0 is the canvas background, and 2 does not exist on "LR"."""
        m = LangtonAntModel(NORMAL)
        recorder = ObserverRecorder()
        m.subject.register(recorder.observer())

        assert m.set_cell_color(state, "#ff0000") is False

        assert m.color_overrides() == {}
        assert recorder.whats() == []

    def test_a_malformed_colour_is_rejected_rather_than_stored(self) -> None:
        m = LangtonAntModel(NORMAL)
        with pytest.raises(ValueError):
            m.set_cell_color(1, "not a colour")
        assert m.color_overrides() == {}

    def test_blank_state_has_no_colour_of_its_own(self) -> None:
        """An untouched cell is the canvas background, not a colour."""
        m = LangtonAntModel(NORMAL)
        assert m.cell_color(0) == ""

    def test_the_reported_overrides_are_a_copy(self) -> None:
        m = LangtonAntModel(NORMAL)
        m.set_cell_color(1, "#ff0000")
        m.color_overrides()[1] = "#000000"
        assert m.cell_color(1) == "#ff0000"

    # -- the canvas (state 0) -------------------------------------------------
    def test_the_canvas_starts_at_the_default_and_can_be_picked(self) -> None:
        m = LangtonAntModel(NORMAL)
        assert m.blank_color() == DEFAULT_BLANK_COLOR
        assert m.blank_override() is None

        assert m.set_blank_color("#102030") is True

        assert m.blank_color() == "#102030"
        assert m.blank_override() == "#102030"
        # Still not a state colour: a blank cell is unpainted, and "" is the answer
        # the canvas reads as "clear this cell". Conflating the two would paint a
        # solid block over every untouched cell.
        assert m.cell_color(0) == ""
        assert 0 not in m.color_overrides()

    def test_a_picked_canvas_colour_notifies_colors_changed_and_resets_nothing(
        self,
    ) -> None:
        m = LangtonAntModel(NORMAL)
        m.add_ant(0, 0)
        m.step(6)
        touched = m.world.touched_count
        recorder = ObserverRecorder()
        m.subject.register(recorder.observer())

        m.set_blank_color("#000000")

        assert recorder.whats() == [Changed.COLORS_CHANGED]
        assert m.step_count == 6
        assert m.world.touched_count == touched

    def test_a_picked_canvas_colour_outlives_every_rule_edit(self) -> None:
        """No ruleset can make state 0 unreachable, so nothing prunes it.

        This is the one colour in the panel that is not indexed by a state, which is
        why it survives even the shrink that drops a state override.
        """
        m = LangtonAntModel(COLOR)
        m.set_rule_string("LRL")
        m.set_blank_color("#102030")

        m.set_rule_string("LR")
        assert m.blank_color() == "#102030"

        m.reset()
        assert m.blank_color() == "#102030"

    # -- ant markers ----------------------------------------------------------
    def test_an_ant_colour_defaults_to_the_identity_ramp(self) -> None:
        """No pick, no override: the marker colour is the palette's, by position."""
        m = LangtonAntModel(NORMAL)
        assert m.ant_color(0) == ant_palette_color(0)
        assert m.ant_color(3) == ant_palette_color(3)
        assert m.ant_color_overrides() == {}

    def test_a_picked_ant_colour_is_keyed_by_roster_position(self) -> None:
        """Slot 1 keeps the pick; slot 0 keeps its default.

        Positional, exactly as the default is: an override stored against an ant id
        would vanish on the next preset reload (new ids) and could not be applied to
        the marker before the ant existed, which is what the legend row shows.
        """
        m = LangtonAntModel(NORMAL)
        assert m.set_ant_color(1, "#808080") is True

        assert m.ant_color(1) == "#808080"
        assert m.ant_color(0) == ant_palette_color(0)
        assert m.ant_color_overrides() == {1: "#808080"}

    def test_an_ant_colour_survives_clear_and_a_fresh_roster(self) -> None:
        """The colour waits in the slot for whoever stands there next."""
        m = LangtonAntModel(NORMAL)
        m.add_ant(0, 0)
        m.add_ant(2, 2)
        m.set_ant_color(1, "#808080")

        m.clear_ants()
        assert m.ant_color(1) == "#808080"

        m.add_ant(0, 0)
        m.add_ant(4, 4)
        assert m.ant_color(1) == "#808080"
        assert m.ant_color_overrides() == {1: "#808080"}

    def test_a_picked_ant_colour_notifies_colors_changed_only(self) -> None:
        m = LangtonAntModel(NORMAL)
        recorder = ObserverRecorder()
        m.subject.register(recorder.observer())

        m.set_ant_color(0, "#00ff00")

        assert recorder.whats() == [Changed.COLORS_CHANGED]
        assert Changed.ANTS_CHANGED not in recorder.whats()

    @pytest.mark.parametrize("slot", [-1, -7])
    def test_a_negative_ant_slot_is_refused(self, slot: int) -> None:
        m = LangtonAntModel(NORMAL)
        recorder = ObserverRecorder()
        m.subject.register(recorder.observer())

        assert m.set_ant_color(slot, "#ff0000") is False

        assert m.ant_color_overrides() == {}
        assert recorder.whats() == []

    # -- customisation as one thing -------------------------------------------
    def test_any_kind_of_pick_counts_as_customized(self) -> None:
        """The reset button lights up for a canvas or an ant, not only a state.

        A button that stayed grey while a hand-painted canvas was on screen would
        promise there was nothing to undo, in the one place the user just did it.
        """
        m = LangtonAntModel(NORMAL)
        assert not m.has_custom_colors()

        assert m.set_blank_color("#102030")
        assert m.has_custom_colors()
        m.reset_color_overrides()
        assert not m.has_custom_colors()

        m.set_ant_color(0, "#00ff00")
        assert m.has_custom_colors()
        m.reset_color_overrides()
        assert not m.has_custom_colors()

        m.set_cell_color(1, "#ff0000")
        assert m.has_custom_colors()

    def test_reset_undoes_all_three_kinds_at_once(self) -> None:
        m = LangtonAntModel(COLOR)
        m.set_rule_string("LRL")
        m.set_cell_color(1, "#ff0000")
        m.set_blank_color("#102030")
        m.set_ant_color(0, "#00ff00")

        m.reset_color_overrides()

        assert m.color_overrides() == {}
        assert m.ant_color_overrides() == {}
        assert m.blank_override() is None
        assert m.blank_color() == DEFAULT_BLANK_COLOR
        assert m.ant_color(0) == ant_palette_color(0)
        assert m.color_palette() == state_palette(3)

    def test_reset_after_one_kind_of_pick_still_notifies_once(self) -> None:
        """A canvas-only pick is still something to undo, so it must repaint."""
        m = LangtonAntModel(NORMAL)
        m.set_blank_color("#102030")
        recorder = ObserverRecorder()
        m.subject.register(recorder.observer())

        m.reset_color_overrides()

        assert recorder.whats() == [Changed.COLORS_CHANGED]


# ---- the rule string's name vs. its internal form --------------------------
class TestRuleNameAndExpansion:
    """``rule_name`` is the label the user typed; ``rule_string`` is what runs.

    The macro grammar (model/rule_macro.py) means the two can differ, so these
    pin which one the rest of the program is allowed to read.
    """

    def test_a_macro_string_is_named_by_what_was_typed(self) -> None:
        m = LangtonAntModel(COLOR)

        m.set_rule_string("((rr)2l)2")

        assert m.rule_name == "((RR)2L)2"
        assert m.rule_string == "RRRRLRRRRL"
        assert m.world.state_count == 10

    def test_the_installed_ruleset_is_the_flat_one(self) -> None:
        """Nothing downstream ever sees parentheses; World indexes the expansion."""
        m = LangtonAntModel(COLOR)

        m.set_rule_string("(RL)3")

        assert [rule.symbol for rule in m.world.rules] == list("RLRLRL")

    def test_a_flat_rule_string_is_named_by_itself(self) -> None:
        """Every preset path: name and form are the same string, so the panels
        never have to show two spellings of one ruleset."""
        m = LangtonAntModel(NORMAL)

        assert m.rule_name == "LR"
        assert m.rule_string == "LR"

    def test_the_name_survives_a_clear_and_an_ant_reset(self) -> None:
        """The ruleset is still in force, so its label still is."""
        m = LangtonAntModel(COLOR)
        m.set_rule_string("(rl)3")
        m.add_ant(0, 0)
        m.step(10)

        m.clear_ants()
        m.reset_ants()

        assert m.rule_name == "(RL)3"
        assert m.rule_string == "RLRLRL"

    def test_a_rejected_string_does_not_relabel_the_live_ruleset(self) -> None:
        """Parsing happens before anything mutates, the name included."""
        m = LangtonAntModel(NORMAL)

        with pytest.raises(RuleError):
            m.set_rule_string("(LR)3")

        assert m.rule_name == "LR"
        assert m.rule_string == "LR"
        assert m.world.state_count == 2

    def test_resetting_the_world_leaves_no_name_behind(self) -> None:
        """No ruleset is in force, so there is nothing to call anything."""
        m = LangtonAntModel(COLOR)
        m.set_rule_string("(RL)3")

        m.reset()

        assert m.rule_name == ""
        assert m.world.state_count == 0

    def test_a_ruleset_installed_directly_is_named_by_its_flat_form(self) -> None:
        """set_rules has no typed spelling to remember, so it renders one."""
        m = LangtonAntModel(COLOR)

        m.set_rules([RULE_BY_SYMBOL[symbol] for symbol in "LRS"])

        assert m.rule_name == "LRS"
        assert m.rule_string == "LRS"

    def test_an_expanded_ruleset_behaves_like_the_flat_one_it_stands_for(self) -> None:
        """The end-to-end point of the grammar: the simulation cannot tell them apart."""
        macro = LangtonAntModel(COLOR)
        macro.set_rule_string("((RR)2L)2")
        macro.add_ant(0, 0)
        macro.step(200)

        flat = LangtonAntModel(COLOR)
        flat.set_rule_string("RRRRLRRRRL")
        flat.add_ant(0, 0)
        flat.step(200)

        assert macro.rule_string == flat.rule_string
        assert macro.world.bounds == flat.world.bounds
        assert macro.step_count == flat.step_count



# ---- heat-map mode --------------------------------------------------------
class TestHeatMapMode:
    """The model remembers how the cells are being coloured, and never resets for it.

    Every cell has carried a ``visit_count`` since the visitor refactor, but whether
    the canvas paints with it is a viewing decision the user should be able to flip
    in the middle of a run. The two properties worth pinning are the ones the colour
    overrides already pin: the mode outlives everything the user does to the world
    (a mode the model forgot would come back wrong after a Clear or a preset), and
    switching it is a ``COLORS_CHANGED``, never a ``RULES_CHANGED``.
    """

    def test_the_heat_map_starts_off(self) -> None:
        """State colouring is the default the whole app was built around."""
        assert LangtonAntModel(NORMAL).heatmap_enabled is False

    def test_switching_it_on_notifies_colors_changed_and_nothing_else(self) -> None:
        """The reset boundary, by enum: a heat map is a recolouring, not an event."""
        m = LangtonAntModel(NORMAL)
        m.add_ant(0, 0)
        m.step(20)
        recorder = ObserverRecorder()
        m.subject.register(recorder.observer())

        assert m.set_heatmap_enabled(True) is True

        assert recorder.whats() == [Changed.COLORS_CHANGED]
        assert Changed.RULES_CHANGED not in recorder.whats()

    def test_switching_it_leaves_the_run_entirely_alone(self) -> None:
        """Same steps, same cells, same rules -- only the reading changed."""
        m = LangtonAntModel(COLOR)
        m.add_ant(0, 0)
        m.step(40)
        before = (
            m.step_count,
            m.world.touched_count,
            m.world.painted_count,
            m.world.state_count,
            m.rule_string,
            m.world.max_visit_count,
            tuple(cell.visit_count for cell in m.world.touched_cells),
        )

        m.set_heatmap_enabled(True)
        m.set_heatmap_enabled(False)

        after = (
            m.step_count,
            m.world.touched_count,
            m.world.painted_count,
            m.world.state_count,
            m.rule_string,
            m.world.max_visit_count,
            tuple(cell.visit_count for cell in m.world.touched_cells),
        )
        assert after == before

    def test_a_repeat_of_the_current_mode_changes_and_notifies_nothing(self) -> None:
        """A box clicked back to where it started must not repaint the canvas."""
        m = LangtonAntModel(NORMAL)
        recorder = ObserverRecorder()
        m.subject.register(recorder.observer())

        assert m.set_heatmap_enabled(False) is False
        assert m.set_heatmap_enabled(True) is True
        assert m.set_heatmap_enabled(True) is False

        assert recorder.whats() == [Changed.COLORS_CHANGED]

    def test_the_mode_survives_clearing_the_world(self) -> None:
        m = LangtonAntModel(NORMAL)
        m.add_ant(0, 0)
        m.step(10)
        m.set_heatmap_enabled(True)

        m.clear_ants()
        m.world.clear()

        assert m.heatmap_enabled is True
        # The history went with the cells, which is what Clear is for.
        assert m.world.max_visit_count == 0

    def test_the_mode_survives_a_rule_edit(self) -> None:
        """A rule edit resets the world, not the way it is looked at."""
        m = LangtonAntModel(COLOR)
        m.set_heatmap_enabled(True)

        m.set_rule_string("RLRN")

        assert m.heatmap_enabled is True
        assert m.world.state_count == 4

    def test_the_mode_survives_a_full_reset(self) -> None:
        """reset() wipes cells, rules and ants -- not what the user chose to see."""
        m = LangtonAntModel(NORMAL)
        m.set_heatmap_enabled(True)

        m.reset()

        assert m.heatmap_enabled is True
        assert m.world.max_visit_count == 0

    def test_the_history_is_kept_whether_or_not_anyone_is_looking(self) -> None:
        """The point of ``visit_count`` living on the cell.

        Heat-map mode is off by default, so switching it on mid-run has to find the
        counts already recorded -- a heat map that only started counting when it was
        turned on would show a blank canvas for the run it was asked to explain.
        """
        m = LangtonAntModel(NORMAL)
        m.add_ant(0, 0)
        m.step(60)

        assert m.heatmap_enabled is False
        assert m.world.max_visit_count >= 4

        m.set_heatmap_enabled(True)
        assert m.world.max_visit_count >= 4


# ---- the heat map's range function ----------------------------------------
class TestHeatRangeFunction:
    """``range(x) = ...``: the arithmetic the heat ramp runs, and its lifetime.

    The compiler's grammar is covered in ``test_heat_range.py`` and the ramp maths in
    ``test_palette.py``. What belongs here is the model's half of the bargain, which is
    the half the panel depends on: an accepted range is a ``COLORS_CHANGED`` and never a
    reset, a rejected one leaves the previous function running and notifies nobody -- so
    the field can hold a half-typed expression while the map keeps colouring -- and the
    choice outlives every change to the world under it, exactly as the mode and the
    picked colours do.

    The domain check is the one thing here with a judgement in it. A range that cannot
    be evaluated at a count the run is holding is refused at the field, because a cell
    it cannot answer for drops to the cold end and reads as a quiet pattern rather than
    a broken formula. It is a check of the run *as it stands*: policing it afterwards
    would mean replacing a scale the user chose from under them, which is worse than one
    cold cell telling them the function has stopped working.
    """

    def test_the_range_starts_linear(self) -> None:
        """``x`` -- the visit count itself -- is what the field opens with."""
        assert LangtonAntModel(NORMAL).heat_range.expression == "x"

    def test_an_accepted_range_notifies_colors_changed_and_nothing_else(self) -> None:
        """The reset boundary again: a different scale is a different reading."""
        m = LangtonAntModel(NORMAL)
        m.add_ant(0, 0)
        m.step(20)
        m.set_heatmap_enabled(True)
        recorder = ObserverRecorder()
        m.subject.register(recorder.observer())

        assert m.set_heat_range("log(x)") is True

        assert recorder.whats() == [Changed.COLORS_CHANGED]
        assert Changed.RULES_CHANGED not in recorder.whats()

    def test_an_accepted_range_leaves_the_run_entirely_alone(self) -> None:
        m = LangtonAntModel(COLOR)
        m.add_ant(0, 0)
        m.step(40)
        before = (
            m.step_count,
            m.world.touched_count,
            m.world.max_visit_count,
            tuple(cell.visit_count for cell in m.world.touched_cells),
            m.rule_string,
        )

        m.set_heat_range("sqrt(x)")

        after = (
            m.step_count,
            m.world.touched_count,
            m.world.max_visit_count,
            tuple(cell.visit_count for cell in m.world.touched_cells),
            m.rule_string,
        )
        assert after == before

    def test_the_compiled_range_is_what_the_ramp_runs(self) -> None:
        """Not just the text: the installed function answers with its own values."""
        m = LangtonAntModel(NORMAL)

        m.set_heat_range("pow(x, 0.5)")

        assert m.heat_range.value(9) == 3.0

    def test_a_rejected_range_leaves_the_previous_one_running_and_says_nothing(
        self,
    ) -> None:
        """The field can hold anything while the map keeps its last good scale."""
        m = LangtonAntModel(NORMAL)
        m.set_heat_range("sqrt(x)")
        recorder = ObserverRecorder()
        m.subject.register(recorder.observer())

        with pytest.raises(HeatRangeError):
            m.set_heat_range("sqrtx)")

        assert m.heat_range.expression == "sqrt(x)"
        assert recorder.whats() == []

    def test_a_range_that_cannot_be_evaluated_here_is_refused(self) -> None:
        """A hole inside the run's own counts is a broken map, not a colour choice."""
        m = LangtonAntModel(NORMAL)
        m.set_rules([RULE_BY_SYMBOL["N"]])
        m.add_ant(0, 0)
        m.step(3)
        assert m.world.max_visit_count == 3

        with pytest.raises(HeatRangeError, match="no value for a visit count"):
            m.set_heat_range("1 / (x - 2)")

        assert m.heat_range.expression == "x"

    def test_a_range_outside_the_run_so_far_is_accepted(self) -> None:
        """The check spans the counts on the map, not every count there could be.

        Refusing ``1 / (x - 50)`` because a run might one day reach 50 would make the
        field unusable; a run that does reach it paints those cells cold, and the cold
        cell is the honest report.
        """
        m = LangtonAntModel(NORMAL)
        m.set_rules([RULE_BY_SYMBOL["N"]])
        m.add_ant(0, 0)
        m.step(3)

        assert m.set_heat_range("1 / (x - 50)") is True
        assert m.heat_range.expression == "1 / (x - 50)"

    def test_a_repetition_of_the_current_range_changes_and_notifies_nothing(self) -> None:
        """A focus-out on a field nobody edited must not repaint a 40 000-cell canvas.

        Surrounding whitespace is not part of a range, so it cannot be a reason to
        recolour: the canonical spelling is what gets compared, which is also the
        spelling the panel and the legend both show.
        """
        m = LangtonAntModel(NORMAL)
        assert m.set_heat_range("sqrt(x)") is True
        recorder = ObserverRecorder()
        m.subject.register(recorder.observer())

        assert m.set_heat_range(" sqrt(x) ") is False
        assert m.set_heat_range("sqrt(x)") is False

        assert recorder.whats() == []

    def test_the_typed_spelling_is_canonicalised(self) -> None:
        """The caret is what people reach for; ``**`` is what runs.

        Whitespace goes too, because the panel and the legend both quote the expression:
        two places showing one range, neither of them able to afford a spelling that is
        not the one in force.
        """
        m = LangtonAntModel(NORMAL)

        m.set_heat_range("  x^2  ")

        assert m.heat_range.expression == "x**2"

    def test_an_empty_field_is_the_default_rather_than_an_error(self) -> None:
        """Someone clearing the box to think gets the linear ramp, not a complaint."""
        m = LangtonAntModel(NORMAL)
        m.set_heat_range("log(x)")

        assert m.set_heat_range("") is True
        assert m.heat_range.expression == "x"

    def test_the_range_survives_clearing_the_world(self) -> None:
        m = LangtonAntModel(NORMAL)
        m.add_ant(0, 0)
        m.step(10)
        m.set_heatmap_enabled(True)
        m.set_heat_range("log(x)")

        m.clear_ants()
        m.world.clear()

        assert m.heat_range.expression == "log(x)"
        assert m.world.max_visit_count == 0

    def test_the_range_survives_a_rule_edit_and_a_full_reset(self) -> None:
        """A rule edit resets the world, not the way it is looked at."""
        m = LangtonAntModel(COLOR)
        m.set_heat_range("sqrt(x)")

        m.set_rule_string("RLRN")
        assert m.heat_range.expression == "sqrt(x)"
        assert m.world.state_count == 4

        m.reset()
        assert m.heat_range.expression == "sqrt(x)"
        assert m.world.state_count == 0
