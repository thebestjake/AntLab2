"""The Colors panel is the controller's legend, and a legend can lie.

Nothing else in the suite checks what the legend *says*. The panel renders
whatever list the controller hands it, so if the controller names states that do
not exist, lists an ant that has been cleared, or gives an ant a swatch that is
not its marker's colour on the canvas, the panel still looks fine -- it is just
wrong.

Rows are read back out of the view rather than asserted against the
controller's internal list, because "what the user sees" is the contract. The
same reasoning covers the Stats panel added to this file: its numbers, and which
ant the dropdown says they belong to, are only observable through the view.
"""

from __future__ import annotations

import math
import re

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtWidgets import QFrame, QLabel, QWidget

from controller.simulation_controller import SimulationController
from model.langton_model import LangtonAntModel
from model.presets import PRESETS
from model.rule_macro import expand
from model.rules import RULE_BY_SYMBOL
from utility.color_keys import ColorKey
from utility.hsv_wheel import layout_for
from utility.palette import (
    DEFAULT_BLANK_COLOR,
    ant_color,
    heat_color,
    heat_ramp_color,
)
from utility.palette import ant_color as default_ant_color
from view.color_picker import WHEEL_SIZE
from view.main_window import MainWindow

PRESET_NAMES = [(p.key, p.label) for p in PRESETS]

#: Every label LangtonAntModel.add_ant can produce, since it prefixes the ant
#: class name. Used to tell an ant row apart from a state row.
ANT_LABEL_PREFIXES = ("NormalAntHead", "ColorAntHead", "StraightAntHead", "UTurnAntHead")


@pytest.fixture()
def stack(qtbot) -> tuple[MainWindow, LangtonAntModel, SimulationController]:
    window = MainWindow(preset_names=PRESET_NAMES)
    qtbot.addWidget(window)
    model = LangtonAntModel()
    controller = SimulationController(window=window, model=model, preset_key="langton")
    return window, model, controller


Stack = tuple[MainWindow, LangtonAntModel, SimulationController]


class TestLegendRows:
    def test_one_row_per_state_the_world_can_hold(self, stack: Stack) -> None:
        """RLR is 3 states, so a cell can hold state 0, 1 or 2.

        The panel used to trail a single "state 1" row here, because loading a
        preset empties the ruleset before installing the new one and the cached
        palette was trusted over the live one.
        """
        window, model, controller = stack
        controller.load_preset("rlr")

        assert model.world.state_count == 3
        assert state_rows(window) == ["state 1", "state 2", "state 0 (blank)"]

    def test_no_row_for_a_state_no_cell_can_reach(self, stack: Stack) -> None:
        """A 2-state ruleset has states 0 and 1; there is no state 2 to swatch."""
        window, model, controller = stack
        controller.load_preset("langton")

        assert model.world.state_count == 2
        assert "state 2" not in state_rows(window)

    def test_legend_lists_ants_that_exist_and_not_the_ones_that_dont(
        self, stack: Stack
    ) -> None:
        """Placing and clearing ants changes the legend.

        The ant rows used to be written only where a preset loads, so Clear left
        four names behind for a world with no ants in it.
        """
        window, model, controller = stack
        controller.load_preset("four_corners")
        assert len(ant_rows(window)) == 4

        controller.on_reset()
        assert ant_rows(window) == []
        assert "ant heads (none placed)" in row_labels(window)

        controller.on_place_ant(3, 3, 0)
        assert len(ant_rows(window)) == 1

    def test_an_ant_s_swatch_is_its_marker_colour(self, stack: Stack) -> None:
        """The arrow on the canvas *is* the ant's identity, so the swatch has to
        be the colour the marker was drawn with, for the same index."""
        window, model, controller = stack
        controller.load_preset("four_corners")

        swatches = swatch_by_label(window)
        for index, ant in enumerate(model.ants):
            assert ant_color(index) in swatches[ant.label]

    def test_state_swatches_match_the_colours_painted_on_the_canvas(
        self, stack: Stack
    ) -> None:
        """Every colour the canvas actually uses has to be named by the legend."""
        window, model, controller = stack
        controller.load_preset("filled_box")
        # Stepping the model fires TICKED, which is what paints the canvas; the
        # legend is being checked against colours that are genuinely on screen.
        model.step(500)

        painted = set(controller._painted.values())
        painted.discard("")
        assert painted, "the canvas should have something on it to check against"

        swatches = swatch_by_label(window)
        for state in range(1, model.world.state_count):
            assert controller._color_for(state) in swatches[f"state {state}"]

        legend_hexes = {
            _swatch_hex(swatches[label]) for label in swatches if label.startswith("state")
        }
        assert painted <= legend_hexes

    def test_cell_rows_and_ant_rows_are_labelled_apart(self, stack: Stack) -> None:
        """The panel answers two questions -- what a cell's colour means, and what
        an arrow's colour means. With no headers between them, an ant name reads
        like a state name."""
        window, _, _ = stack
        labels = row_labels(window)

        assert labels[0] == "cells"
        ant_header = next(i for i, label in enumerate(labels) if label.startswith("ant heads"))
        assert all(label.startswith("state") for label in labels[1:ant_header])
        assert ant_rows(window) == labels[ant_header + 1:]

    def test_a_rejected_rule_string_leaves_the_legend_on_the_live_ruleset(
        self, stack: Stack
    ) -> None:
        """When input is rejected the world keeps the last valid ruleset, so the
        legend must keep describing that one instead of the typed-in text."""
        window, model, controller = stack
        controller.load_preset("rlr")

        controller.on_rule_string("XX")  # not a symbol ColorAnt accepts

        assert model.world.state_count == 3
        assert state_rows(window) == ["state 1", "state 2", "state 0 (blank)"]


class TestStatsPanel:
    """The Stats panel is the controller's numbers, and the dropdown says whose.

    The panel renders whatever rows the controller writes, so a wrong tally, a
    stale selection, or a section still describing an ant the world no longer
    has all look perfectly fine on screen. The rows are therefore read back out
    of the view, which is what the user actually sees.
    """

    def test_the_world_section_describes_the_run(self, stack: Stack) -> None:
        window, model, controller = stack
        controller.load_preset("langton")
        model.step(6)

        rows = dict(world_rows(window))
        assert rows["Steps"] == "6"
        assert rows["Visited cells"] == str(model.world.touched_count)
        assert rows["Total moves"] == str(model.stats.total_moves)
        assert rows["L moves"] == str(model.stats.moves_by_symbol["L"])
        assert rows["R moves"] == str(model.stats.moves_by_symbol["R"])

    def test_painted_cells_is_the_canvas_not_the_history(self, stack: Stack) -> None:
        """On LR, cells cycle back to blank, so touched and painted differ.

        The panel used to show only the touched count, which invited the reader
        to assume the canvas held that many cells. It holds far fewer.
        """
        window, model, controller = stack
        controller.load_preset("langton")
        model.step(6)

        painted = sum(1 for cell in model.world.touched_cells if cell.state != 0)
        rows = dict(world_rows(window))
        assert int(rows["Painted cells"]) == painted
        assert int(rows["Painted cells"]) <= int(rows["Visited cells"])

    def test_the_state_rows_add_up_to_every_cell_touched(self, stack: Stack) -> None:
        """The distribution is the panel's "which states, how often".

        It has to agree with the model's own counts and with Visited cells, or
        the panel is describing a world the model is not running.
        """
        window, model, controller = stack
        controller.load_preset("filled_box")
        model.step(40)

        rows = dict(world_rows(window))
        states = {
            label: value
            for label, value in rows.items()
            if label.startswith("cells in state")
        }
        counts = model.world.state_counts()
        assert states, "a stepped 9-state world has touched cells to count"
        assert states == {f"cells in state {state}": str(count) for state, count in counts.items()}
        assert sum(int(value) for value in states.values()) == model.world.touched_count

    def test_only_rules_in_the_ruleset_get_a_tally_row(self, stack: Stack) -> None:
        """An "S moves" row on an LR ruleset promises a rule no state uses."""
        window, _, controller = stack
        controller.load_preset("langton")

        labels = [label for label, _ in world_rows(window)]
        assert "L moves" in labels
        assert "R moves" in labels
        assert "S moves" not in labels
        assert "U moves" not in labels

    def test_the_dropdown_lists_one_entry_per_ant(self, stack: Stack) -> None:
        window, model, controller = stack
        controller.load_preset("four_corners")

        assert ant_choices(window) == [(ant.label, ant.ant_id) for ant in model.ants]

    def test_the_ant_section_describes_the_selected_ant(self, stack: Stack) -> None:
        window, model, controller = stack
        controller.load_preset("four_corners")
        controller.on_step()

        first = model.ants[0]
        rows = dict(selected_ant_rows(window))
        assert rows["Position"] == f"{first.pos_x}, {first.pos_y}"
        assert rows["Facing"] == first.direction_name
        assert rows["Placed at"] == f"{first.start_x}, {first.start_y}"
        assert rows["Moves"] == "1"

    def test_the_dropdown_switches_which_ant_is_described(self, stack: Stack) -> None:
        """The end-to-end path: combo click -> intent -> controller -> panel."""
        window, model, controller = stack
        controller.load_preset("four_corners")
        model.step(7)

        window.ant_select_combo.setCurrentIndex(2)

        third = model.ants[2]
        rows = dict(selected_ant_rows(window))
        assert rows["Position"] == f"{third.pos_x}, {third.pos_y}"
        assert rows["Placed at"] == f"{third.start_x}, {third.start_y}"
        assert rows["Moves"] == str(model.stats.per_ant[third.ant_id].total_moves)

    def test_the_selection_survives_the_next_tick(self, stack: Stack) -> None:
        """The dropdown is refilled on every tick; that must not steal the choice."""
        window, model, controller = stack
        controller.load_preset("four_corners")
        window.ant_select_combo.setCurrentIndex(2)

        controller.on_step()

        third = model.ants[2]
        assert window.ant_select_combo.currentData() == third.ant_id
        assert dict(selected_ant_rows(window))["Position"] == f"{third.pos_x}, {third.pos_y}"

    def test_a_stay_ruleset_gets_its_own_tally_row(self, stack: Stack) -> None:
        """N is a rule like any other, so the panel has to count its applications.

        "N moves" is applications of the rule, not distance: an N step is the
        one step that covers no ground at all, which is why Visited cells is the
        row that shows the difference rather than Total moves.
        """
        window, model, controller = stack
        controller.on_ant_type("ColorAntHeadVisitor")
        controller.on_rule_string("LLN")
        model.step(9)

        rows = dict(world_rows(window))
        labels = [label for label, _ in world_rows(window)]
        assert "N moves" in labels
        assert rows["N moves"] == str(model.stats.moves_by_symbol["N"])
        assert int(rows["N moves"]) >= 1        # a revisited state-2 cell
        assert int(rows["Total moves"]) == 9
        assert "R moves" not in labels          # not in this ruleset
        # Fixed order, not first-seen order: N comes after L either way.
        assert labels.index("L moves") < labels.index("N moves")

    def test_stay_has_no_row_on_a_ruleset_that_lacks_it(self, stack: Stack) -> None:
        window, _, controller = stack
        controller.load_preset("langton")

        assert "N moves" not in [label for label, _ in world_rows(window)]



class TestColorPicking:
    """The colour path end to end: swatch press, wheel, commit, canvas.

    The pieces each have their own tests -- the wheel's maths in test_hsv_wheel.py,
    the popup's behaviour in test_color_picker.py, the legend's pick key in
    test_main_window.py. What is only visible here is the wiring between them: that
    a pressed row opens a picker seeded from the *model's* colour, that committing
    it recolours the canvas and the legend together, and that it does not touch the
    run in progress -- no step moved, no cell cleared. That last part is the whole
    reason ``COLORS_CHANGED`` is a separate notification from ``RULES_CHANGED``, and
    until something in the app emitted it, it was a rule with no test.
    """

    def test_a_committed_colour_recolours_without_touching_the_run(
        self, stack: Stack, qtbot
    ) -> None:
        window, model, controller = stack
        controller.load_preset("filled_box")
        model.step(40)
        steps_before = model.step_count
        painted_before = dict(controller._painted)
        # What state 1 was painted with before the pick, so the loop below can tell a
        # recoloured cell from an untouched one: ``_painted`` holds colours, not states.
        state_one_before = controller._color_for(1)
        assert painted_before, "the canvas has to have cells to recolour"
        assert controller._color_for(1) in painted_before.values(), (
            "state 1 has to be on screen"
        )

        # Shown, because this test presses widgets rather than firing signals, and
        # the picker's placement is computed from global screen coordinates -- which
        # an unshown window reports as a placeholder.
        window.show()
        qtbot.waitForWindowShown(window)

        # Press the row's swatch -- the real widget, not a hand-fired signal.
        qtbot.mouseClick(_swatch_widget(window, "state 1"), Qt.MouseButton.LeftButton)
        assert window.color_picker.is_picking
        assert window.color_picker.key == ColorKey.state(1)
        # Seeded from the model, not from the stylesheet it is drawn from.
        assert window.color_picker.current_hex() == model.cell_color(1)

        # Mid-left of the square: zero saturation, half value, so grey whatever
        # the hue. Then close it, which is the half of the design that makes this
        # one change rather than sixty.
        layout = layout_for(WHEEL_SIZE)
        qtbot.mousePress(
            window.color_picker.wheel,
            Qt.MouseButton.LeftButton,
            pos=QPoint(int(layout.square_left), int(layout.center_y)),
        )
        qtbot.mouseClick(window.color_picker.done_button, Qt.MouseButton.LeftButton)

        # The model remembers it, the canvas paints it, and the legend says it.
        assert model.cell_color(1) == "#808080"
        assert model.color_overrides() == {1: "#808080"}
        assert "#808080" in swatch_by_label(window)["state 1"]
        for (x, y), colour in painted_before.items():
            if colour == state_one_before:
                assert window.grid_view.cell_color(x, y) == "#808080"
            else:
                assert window.grid_view.cell_color(x, y) == colour

        # And the run itself is untouched: same step count, same cells painted.
        assert model.step_count == steps_before
        assert set(controller._painted) == set(painted_before), (
            "the same cells are on the canvas -- only their colours moved"
        )
        assert model.world.painted_count == len(painted_before)
        # The one affordance the feature costs, now that there is something to undo.
        assert window.reset_colors_button.isEnabled()

    def test_a_picked_colour_survives_clear_and_a_preset_reload(
        self, stack: Stack
    ) -> None:
        """The decision the whole feature turns on, at the controller level.

        ``COLORS_CHANGED`` must not reset the world, and a preset load must not
        quietly wipe a colour the user spent time finding.
        """
        window, model, controller = stack
        controller.load_preset("rlr")
        assert model.set_cell_color(2, "#00ff00")

        controller.on_reset()
        assert model.cell_color(2) == "#00ff00"

        controller.load_preset("rrl")  # 3 states again, so state 2 still exists
        assert model.cell_color(2) == "#00ff00"
        assert "#00ff00" in swatch_by_label(window)["state 2"]

    def test_reset_colors_restores_the_derived_ramp(self, stack: Stack, qtbot) -> None:
        from utility.palette import state_palette

        window, model, controller = stack
        controller.load_preset("rlr")
        model.set_cell_color(1, "#ff0000")
        assert window.reset_colors_button.isEnabled()

        qtbot.mouseClick(window.reset_colors_button, Qt.MouseButton.LeftButton)

        assert model.color_overrides() == {}
        assert model.color_palette() == state_palette(model.world.state_count)
        assert not window.reset_colors_button.isEnabled()
        assert _swatch_hex(swatch_by_label(window)["state 1"]) == model.cell_color(1)

    def test_the_canvas_row_recolours_the_canvas_itself(
        self, stack: Stack, qtbot
    ) -> None:
        """State 0 is the one legend row that is not a cell fill.

        A blank cell has no item on the canvas -- the sparse world simply does not
        draw it -- so the colour a user picks for state 0 has to land on the view's
        background brush. Nothing else in the repaint path can carry it: there are
        no state-0 cells to diff and no items to recolour, so a controller that only
        walked painted cells would apply this colour to nothing at all.
        """
        window, model, controller = stack
        controller.load_preset("filled_box")
        model.step(40)
        painted_before = dict(controller._painted)
        steps_before = model.step_count
        window.show()
        qtbot.waitForWindowShown(window)

        assert model.blank_color() == DEFAULT_BLANK_COLOR
        assert window.grid_view.background_color() == DEFAULT_BLANK_COLOR

        qtbot.mouseClick(
            _swatch_widget(window, "state 0 (blank)"), Qt.MouseButton.LeftButton
        )
        assert window.color_picker.key == ColorKey.blank()

        # Press the middle of the square's right edge: full saturation, half value.
        # The ring is the wrong control here -- the canvas starts white, and a white
        # seed has no saturation for a hue drag to rotate.
        layout = layout_for(WHEEL_SIZE)
        qtbot.mousePress(
            window.color_picker.wheel,
            Qt.MouseButton.LeftButton,
            pos=QPoint(int(layout.square_right), int(layout.center_y)),
        )
        chosen = window.color_picker.current_hex()
        assert chosen != DEFAULT_BLANK_COLOR
        qtbot.mouseClick(window.color_picker.done_button, Qt.MouseButton.LeftButton)

        assert model.blank_color() == chosen
        assert model.blank_override() == chosen
        assert window.grid_view.background_color() == chosen
        assert chosen in swatch_by_label(window)["state 0 (blank)"]
        # The painted cells keep their own colours, and the run did not move.
        for (x, y), colour in painted_before.items():
            assert window.grid_view.cell_color(x, y) == colour
        assert model.step_count == steps_before
        assert controller._painted == painted_before

    def test_the_blank_row_is_never_a_state_override(self, stack: Stack) -> None:
        """The two zero-ish things stay separate all the way down.

        ``ColorKey.blank()`` must not reach the model as state 0 -- an override
        there would be a colour for a cell that is never painted, and the canvas
        would stay white while the legend claimed otherwise.
        """
        window, model, controller = stack
        controller.load_preset("rlr")

        controller.on_color_committed(ColorKey.blank(), "#ff0000")

        assert model.color_overrides() == {}
        assert model.blank_color() == "#ff0000"
        assert model.cell_color(0) == ""
        assert window.grid_view.background_color() == "#ff0000"

    def test_an_ant_row_recolours_that_marker_and_waits_for_the_next_ant(
        self, stack: Stack, qtbot
    ) -> None:
        """Ant colours belong to the roster position, not the ant object.

        The default is positional (``utility.palette.ant_color(index)``), so a pick
        has to be too, or the legend row and the marker disagree. The consequence
        worth pinning is the useful one: Clear may empty the roster and a preset may
        build a fresh one, and the colour chosen for slot 1 is still there when an
        ant stands in it again.
        """
        window, model, controller = stack
        controller.load_preset("four_corners")
        assert model.ant_count >= 2, "this test is about slots not colliding"
        second_label = model.ants[1].label
        window.show()
        qtbot.waitForWindowShown(window)

        # Slot 1's row, pressed for real.
        qtbot.mouseClick(_swatch_widget(window, second_label), Qt.MouseButton.LeftButton)
        assert window.color_picker.key == ColorKey.ant(1)
        assert window.color_picker.current_hex() == model.ant_color(1)

        layout = layout_for(WHEEL_SIZE)
        qtbot.mousePress(
            window.color_picker.wheel,
            Qt.MouseButton.LeftButton,
            pos=QPoint(int(layout.square_left), int(layout.center_y)),
        )
        qtbot.mouseClick(window.color_picker.done_button, Qt.MouseButton.LeftButton)

        # Only slot 1 changed, on the canvas and in the legend.
        assert model.ant_color(1) == "#808080"
        assert model.ant_color(0) == default_ant_color(0)
        assert "#808080" in swatch_by_label(window)[second_label]
        assert (
            _swatch_hex(swatch_by_label(window)[model.ants[0].label])
            == model.ant_color(0)
        )
        marker_colors = [item.brush().color().name() for item in window.grid_view._markers]
        assert marker_colors[1] == "#808080"
        assert marker_colors[0] == model.ant_color(0)

        # Clear empties the roster; the pick waits for the next ant in slot 1.
        controller.on_reset()
        assert model.ant_color_overrides() == {1: "#808080"}
        model.add_ant(0, 0)
        model.add_ant(2, 2)
        assert model.ant_color(1) == "#808080"
        assert [i.brush().color().name() for i in window.grid_view._markers][1] == "#808080"

    def test_reset_colors_undoes_every_kind_of_pick(self, stack: Stack, qtbot) -> None:
        """One button, everything custom -- and it lights up for any of them.

        A reset that only knew about state colours would sit there disabled while a
        hand-painted canvas and ant heads were still on screen.
        """
        from utility.palette import state_palette

        window, model, controller = stack
        controller.load_preset("rlr")
        window.show()
        qtbot.waitForWindowShown(window)

        model.set_blank_color("#102030")
        model.set_ant_color(0, "#00ff00")
        model.set_cell_color(1, "#ff0000")
        assert model.has_custom_colors()
        assert window.reset_colors_button.isEnabled()

        qtbot.mouseClick(window.reset_colors_button, Qt.MouseButton.LeftButton)

        assert model.color_overrides() == {}
        assert model.ant_color_overrides() == {}
        assert model.blank_override() is None
        assert model.blank_color() == DEFAULT_BLANK_COLOR
        assert not model.has_custom_colors()
        assert not window.reset_colors_button.isEnabled()
        assert model.color_palette() == state_palette(model.world.state_count)
        assert window.grid_view.background_color() == DEFAULT_BLANK_COLOR
        rows = swatch_by_label(window)
        assert _swatch_hex(rows["state 1"]) == model.cell_color(1)
        assert _swatch_hex(rows["state 0 (blank)"]) == DEFAULT_BLANK_COLOR
        assert _swatch_hex(rows[model.ants[0].label]) == model.ant_color(0)

    def test_a_colour_for_a_state_that_stops_existing_is_refused(
        self, stack: Stack
    ) -> None:
        """The ruleset shrank under the pick; say so instead of painting nothing."""
        window, model, controller = stack
        controller.load_preset("rlr")

        controller.on_color_committed(ColorKey.state(7), "#ff0000")

        assert model.color_overrides() == {}
        assert "Nothing to recolour" in window.status_label.text()


class TestCanvasRepaint:
    """How much of the canvas one tick is allowed to revisit.

    The repaint pass used to rebuild a dict of every touched cell and walk it on
    *every ant tick*, so a run got slower as it grew: 271 ms per tick at 100
    steps per tick with a few thousand cells. The model journals the positions it
    moved on, so the canvas now follows the ants instead of the atlas.
    """

    def test_a_tick_repaints_only_the_cells_the_ants_touched(self, stack: Stack) -> None:
        window, model, controller = stack
        controller.load_preset("langton")
        model.step(2_000)

        touched = model.world.touched_count
        assert touched > 100, "a 2k-step run should have built a canvas to rescan"

        calls = _paint_spy(window)
        model.step(1)

        # One ant, one cell under it: the tick cannot justify walking the canvas.
        assert 0 < len(calls) <= 2
        assert {pos for _, pos in calls} <= set(model.world.touched_positions)

    def test_a_second_pass_painting_nothing_is_the_normal_case(self, stack: Stack) -> None:
        """The journal drains: a repaint pass with nothing changed paints nothing.

        This is what keeps the pass cheap when it runs once per ant tick rather
        than once per frame -- the second, third and hundredth pass in a burst
        have no work to do until the model moves something again.
        """
        window, model, controller = stack
        controller.load_preset("langton")
        model.step(20)

        calls = _paint_spy(window)
        controller._repaint_changed_cells()
        controller._repaint_changed_cells()

        assert calls == []
        assert window.grid_view.painted_count() == model.world.painted_count


class TestOneSyncPerFrame:
    """One frame, one view sync -- however many ant ticks Steps-per-tick asked for.

    ``TICKED`` goes out per ant tick, so ``Steps: 100`` used to mean a hundred
    canvas diffs, marker rebuilds and Stats panel refreshes per frame, ninety nine
    of them invisible. That refresh work was the bulk of what running cost, and it
    is what made a busy ruleset feel like it could not keep up.
    """

    def _spies(self, window: MainWindow) -> tuple[list, list]:
        """Count Stats-panel writes and marker rebuilds, still letting them happen."""
        stats_calls: list = []
        marker_calls: list = []
        real_stats = window.set_world_stats
        real_markers = window.grid_view.set_ant_markers

        window.set_world_stats = lambda rows: (stats_calls.append(rows), real_stats(rows))[1]
        window.grid_view.set_ant_markers = (
            lambda marks: (marker_calls.append(marks), real_markers(marks))[1]
        )
        return stats_calls, marker_calls

    def test_a_batch_of_steps_refreshes_the_view_once(self, stack: Stack) -> None:
        window, _, controller = stack
        controller.load_preset("langton")
        controller.on_steps_per_tick(25)

        stats_calls, marker_calls = self._spies(window)
        controller.on_step()

        assert len(stats_calls) == 1
        assert len(marker_calls) == 1

    def test_the_one_sync_still_paints_everything_the_batch_moved(
        self, stack: Stack
    ) -> None:
        """Coalescing must not lose cells: the journal accumulates across ticks."""
        window, model, controller = stack
        controller.load_preset("stay_lane")
        controller.on_steps_per_tick(200)

        controller.on_step()

        assert model.world.touched_count > 40      # 200 ticks touched many cells
        assert window.grid_view.painted_count() == model.world.painted_count
        wrong = [
            (cell.pos_x, cell.pos_y, cell.state)
            for cell in model.world.touched_cells
            if not (
                (model.cell_color(cell.state) == ""
                 and window.grid_view.cell_color(cell.pos_x, cell.pos_y) is None)
                or window.grid_view.cell_color(cell.pos_x, cell.pos_y)
                == model.cell_color(cell.state)
            )
        ]
        assert wrong == []

    def test_stepping_the_model_directly_still_syncs_every_tick(
        self, stack: Stack
    ) -> None:
        """The batching belongs to the controller's frame, not to the model."""
        window, model, controller = stack
        controller.load_preset("langton")

        model.step(30)

        assert window.grid_view.painted_count() == model.world.painted_count


class TestStayRuleDisplay:
    """What the Rules panel says about N, and what it refuses for Langton's ant.

    The grammar hint and the ruleset readout are both rendered from the tables in
    model/rules.py, so a symbol that parses but is never explained (or is
    explained for an ant type that rejects it) is a lie the user cannot check.
    """

    def test_the_hint_lists_stay_for_every_type_that_takes_it(
        self, stack: Stack
    ) -> None:
        window, _, controller = stack
        for visitor_name in (
            "ColorAntHeadVisitor",
            "StraightAntHeadVisitor",
            "UTurnAntHeadVisitor",
        ):
            controller.on_ant_type(visitor_name)
            assert "N" in window.grammar_label.text().split("accepts")[1]

    def test_the_hint_omits_stay_for_the_normal_ant(self, stack: Stack) -> None:
        window, _, controller = stack
        controller.on_ant_type("NormalAntHeadVisitor")

        assert window.grammar_label.text().split("accepts")[1] == " L R (exactly 2 rules)."

    def test_the_rules_text_explains_stay(self, stack: Stack) -> None:
        window, _, controller = stack
        controller.on_ant_type("UTurnAntHeadVisitor")
        controller.on_rule_string("LRSUN")

        assert "N=stay" in window.rules_text.toPlainText()

    def test_typing_stay_for_the_normal_ant_is_refused_with_a_reason(
        self, stack: Stack
    ) -> None:
        """Langton's ant keeps its two states; the status line says why."""
        window, model, controller = stack
        controller.load_preset("langton")

        controller.on_rule_string("LRN")

        assert model.world.state_count == 2
        assert "'N' not valid" in window.status_label.text()
        assert model.rule_string == "LR"


class TestMacroRuleStrings:
    """The group/count grammar, end to end through the controller.

    The invariant the rest of the UI depends on: the editable box belongs to the
    user and keeps their spelling, while the model, the read-only panel and the
    status line all speak the flat expansion.
    """

    def test_applying_a_macro_leaves_the_box_exactly_as_typed(
        self, stack: Stack
    ) -> None:
        """The expansion is not what anyone typed; overwriting it there would
        both lose the shorthand and change what the next apply installs."""
        window, model, controller = stack
        controller.load_preset("rrll")
        window.rule_input.setPlainText("((rr)2l)2")

        controller.on_rule_string(window.rule_input.toPlainText())

        assert window.rule_input.toPlainText() == "((rr)2l)2"
        assert model.rule_string == "RRRRLRRRRL"
        assert model.world.state_count == 10

    def test_the_panel_shows_the_typed_name_and_the_flat_form_side_by_side(
        self, stack: Stack
    ) -> None:
        window, _, controller = stack
        controller.load_preset("rrll")

        controller.on_rule_string("(RL)3")

        lines = [line.strip() for line in window.rules_text.toPlainText().splitlines()]
        assert "(RL)3 = RLRLRL" in lines

    def test_the_panel_shows_one_spelling_when_they_are_the_same(
        self, stack: Stack
    ) -> None:
        """No ``=`` for a flat rule string: two copies of ``LR`` would read as
        though something had been translated."""
        window, _, controller = stack

        controller.load_preset("langton")

        lines = [line.strip() for line in window.rules_text.toPlainText().splitlines()]
        assert "LR" in lines
        assert not any(" = " in line for line in lines if not line.startswith("groups"))

    def test_the_status_line_names_the_ruleset_that_is_actually_live(
        self, stack: Stack
    ) -> None:
        window, _, controller = stack
        controller.load_preset("rrll")

        controller.on_rule_string("(RL)3")

        assert "Rules set to (RL)3 = RLRLRL (6 states)" in window.status_label.text()

    def test_a_macro_rule_string_repaints_the_canvas_for_its_own_state_count(
        self, stack: Stack
    ) -> None:
        """Ten states means ten colour rows, however few characters were typed."""
        window, model, controller = stack
        controller.load_preset("rrll")

        controller.on_rule_string("((RR)2L)2")

        assert model.world.state_count == 10
        assert "state 9" in state_rows(window)

    def test_a_rejected_macro_keeps_the_box_and_the_ruleset(self, stack: Stack) -> None:
        """An unclosed group is a typo, and the text is what fixes a typo."""
        window, model, controller = stack
        controller.load_preset("langton")
        window.rule_input.setPlainText("(LR")

        controller.on_rule_string(window.rule_input.toPlainText())

        assert "Unclosed group" in window.status_label.text()
        assert window.rule_input.toPlainText() == "(LR"
        assert model.rule_string == "LR"
        assert model.world.state_count == 2

    def test_the_rules_panel_shows_the_syntax_it_actually_accepts(
        self, stack: Stack
    ) -> None:
        """Otherwise the shorthand is undiscoverable: nothing else spells it out."""
        window, _, controller = stack

        controller.load_preset("langton")

        text = window.rules_text.toPlainText()
        assert "groups repeat:" in text
        assert "((RR)2L)2" in text

    def test_every_example_in_the_syntax_hint_really_expands_as_shown(
        self, stack: Stack
    ) -> None:
        """The hint is prose written next to the parser, and a wrong example in
        it is a lie the user can check for free -- the same reason the grammar
        hint is rendered off the ``GRAMMARS`` table."""
        window, _, controller = stack
        controller.load_preset("langton")

        hint = next(
            line
            for line in window.rules_text.toPlainText().splitlines()
            if line.startswith("groups repeat:")
        )
        examples = re.findall(r"([A-Z()\d]+) = ([A-Z]+)", hint)
        assert examples
        for example, claimed in examples:
            assert expand(example) == claimed

    def test_loading_a_preset_does_replace_the_box(self, stack: Stack) -> None:
        """The controller changed the ruleset, so the old text describes nothing."""
        window, _, controller = stack
        controller.load_preset("rrll")
        window.rule_input.setPlainText("((rr)2l)2")

        controller.load_preset("lrlr")

        assert window.rule_input.toPlainText() == "RLRL"

    def test_an_ant_type_fallback_replaces_the_box_too(self, stack: Stack) -> None:
        """Same reasoning: the installed rules is the new type's default."""
        window, model, controller = stack
        controller.load_preset("rrll")

        controller.on_rule_string("(LR)2")
        controller.on_ant_type("NormalAntHeadVisitor")

        assert model.rule_string == "LR"
        assert model.rule_name == "LR"
        assert window.rule_input.toPlainText() == "LR"

    def test_lowercase_input_stays_lowercase_in_the_box_but_is_named_upper(
        self, stack: Stack
    ) -> None:
        """The box is the user's text, warts and all; only the label canonicalises."""
        window, model, controller = stack
        controller.load_preset("rrll")
        window.rule_input.setPlainText("(rl)3")

        controller.on_rule_string(window.rule_input.toPlainText())

        assert window.rule_input.toPlainText() == "(rl)3"
        assert model.rule_name == "(RL)3"
        assert model.rule_string == "RLRLRL"



class TestHeatMap:
    """The heat map end to end: checkbox, model mode, canvas, legend.

    The pieces each have their own tests -- the ramp's maths in ``test_palette.py``,
    the mode's notifications in ``test_model_stepping.py``, the box's intent signal in
    ``test_main_window.py``. What is only visible here is the wiring: that one click
    repaints the *same* run in different colours, that the canvas then shows cells state
    colouring hides, that the legend stops naming states and starts naming the span the
    colours run over, and that the simulation does not move by a step.

    Also only visible here: the scale. A cell's colour is interpolated between one visit
    and the run's busiest cell, so the map has to follow that maximum as it grows. The
    design this replaced pinned the top of the scale a margin above an old maximum and
    left every other cell measured against it, which is the bug these tests are written
    against.
    """

    def test_one_click_recolours_the_run_it_is_already_showing(
        self, stack: Stack, qtbot
    ) -> None:
        """The whole feature, and the run it must not disturb."""
        window, model, controller = stack
        controller.load_preset("langton")
        model.step(300)
        steps_before = model.step_count
        touched_before = model.world.touched_count
        busiest_before = model.world.max_visit_count
        assert busiest_before > 2, "a 300-step run has history to show"

        window.show()
        qtbot.waitForWindowShown(window)
        with qtbot.waitSignal(window.heatmap_toggled, timeout=500) as blocker:
            qtbot.mouseClick(window.heatmap_check, Qt.MouseButton.LeftButton)
        assert blocker.args == [True]

        assert model.heatmap_enabled is True
        assert window.heatmap_enabled() is True

        # Every visited cell now has an item on the canvas -- including the ones
        # that sit in state 0 right now, which state colouring leaves invisible.
        visited = sum(1 for cell in model.world.touched_cells if cell.visit_count > 0)
        assert window.grid_view.painted_count() == visited
        assert visited > model.world.painted_count, (
            "on LR every other visit returns a cell to state 0, so the heat map "
            "must show cells the state colouring cannot"
        )

        # Each one carries the colour its own count stands for on the live scale.
        top = model.world.max_visit_count
        wrong = [
            (cell.pos_x, cell.pos_y, cell.visit_count)
            for cell in model.world.touched_cells
            if window.grid_view.cell_color(cell.pos_x, cell.pos_y)
            != heat_color(cell.visit_count, top)
        ]
        assert wrong == []

        # And nothing about the run itself moved.
        assert model.step_count == steps_before
        assert model.world.touched_count == touched_before
        assert model.world.max_visit_count == busiest_before

    def test_the_top_of_the_scale_is_the_busiest_cell_and_nothing_else(
        self, stack: Stack
    ) -> None:
        """No margin, no pinned number: the hottest cell is the busiest one."""
        window, model, controller = stack
        controller.load_preset("langton")
        model.step(120)

        controller.on_heatmap(True)

        assert controller._heat_scale == model.world.max_visit_count
        busiest = max(model.world.touched_cells, key=lambda cell: cell.visit_count)
        assert (
            window.grid_view.cell_color(busiest.pos_x, busiest.pos_y)
            == heat_ramp_color(1.0)
        )

    def test_the_whole_map_follows_the_maximum_as_the_run_grows(
        self, stack: Stack
    ) -> None:
        """The complaint this answers, pinned.

        A colour stands for a fraction of the busiest cell, so a scale that stays where
        it was while the run keeps walking paints a stale map: the cells the ant has not
        been near for a thousand steps quietly stop meaning anything. Every visited cell
        is checked against the maximum the run holds *now*, not the one it held when the
        map was switched on.
        """
        window, model, controller = stack
        controller.load_preset("langton")
        model.step(100)
        controller.on_heatmap(True)
        assert model.world.max_visit_count > 3

        model.step(500)

        top = model.world.max_visit_count
        assert controller._heat_scale == top
        assert _painted_snapshot(window) == {
            (cell.pos_x, cell.pos_y): heat_color(cell.visit_count, top)
            for cell in model.world.touched_cells
            if cell.visit_count > 0
        }

    def test_a_cell_that_outruns_everything_else_moves_the_top_at_once(
        self, stack: Stack
    ) -> None:
        """Force the case rather than wait for it: one cell, stepped by hand.

        The hottest colour has to arrive the frame the run finds a busier cell, and the
        cells it leaves behind have to cool the same frame. A pinned scale would hold
        both of those off for as long as its headroom lasted.
        """
        window, model, controller = stack
        controller.load_preset("langton")
        model.step(60)
        controller.on_heatmap(True)

        busiest = max(model.world.touched_cells, key=lambda cell: cell.visit_count)
        for _ in range(3 * model.world.max_visit_count):
            model.world.step_cell(busiest)
        model.step(1)

        top = model.world.max_visit_count
        assert controller._heat_scale == top
        assert (
            window.grid_view.cell_color(busiest.pos_x, busiest.pos_y)
            == heat_ramp_color(1.0)
        )
        quieter = [
            cell
            for cell in model.world.touched_cells
            if 0 < cell.visit_count < top
            and (cell.pos_x, cell.pos_y) != (busiest.pos_x, busiest.pos_y)
        ]
        assert quieter, "the run left cells behind to cool"
        for cell in quieter:
            assert window.grid_view.cell_color(cell.pos_x, cell.pos_y) == heat_color(
                cell.visit_count, top
            )

    def test_the_map_is_a_gradient_and_not_a_handful_of_buckets(
        self, stack: Stack
    ) -> None:
        """Neighbours in visits look like neighbours on the canvas.

        A real run, checked through the canvas rather than through the maths: across the
        spread of counts a 400-step trace produces, every count is painted its own
        colour. That is what makes a gradient readable -- where the map changes colour is
        where the run's traffic changes -- and no bucketed ramp manages it, because a
        bucket's inside is exactly the part the reader has to guess.
        """
        window, model, controller = stack
        controller.load_preset("langton")
        model.step(400)
        controller.on_heatmap(True)

        by_count = {
            cell.visit_count: window.grid_view.cell_color(cell.pos_x, cell.pos_y)
            for cell in model.world.touched_cells
            if cell.visit_count > 0
        }
        assert len(by_count) > 10, "a 400-step run spans plenty of counts"
        assert len(set(by_count.values())) == len(by_count), (
            "two different counts share a colour, so the map is bucketing again"
        )
        assert by_count[1] != by_count[model.world.max_visit_count]

    def test_the_legend_names_the_span_and_holds_no_ramp_swatch(
        self, stack: Stack
    ) -> None:
        """A legend reading "state 1" above a canvas coloured by history lies.

        The ramp is a continuum, so there is no set of colours left to list: the panel
        names the span the gradient runs over, and the blank and ant rows stay, because
        a heat map recolours cells -- not the canvas, not the markers -- and those rows
        are still how those colours get picked.
        """
        window, model, controller = stack
        controller.load_preset("rlr")
        model.step(60)

        controller.on_heatmap(True)

        labels = row_labels(window)
        assert model.world.max_visit_count > 1, "a 60-step run has a span to name"
        assert labels[0] == (
            f"cells (visits: 1-{model.world.max_visit_count}, coldest to hottest, "
            "range(x) = x)"
        )
        assert not [
            label for label in labels if label.startswith("state ") and "blank" not in label
        ]
        # The only swatches the panel offers are the ones a user can actually pick:
        # the canvas and the ant heads. Nothing in the ramp, because a gradient has no
        # discrete colours to show.
        assert set(swatch_by_label(window)) == {"state 0 (blank)", *ant_rows(window)}

        # Turning it back off puts the state ramp back, keys and all.
        controller.on_heatmap(False)
        assert state_rows(window) == ["state 1", "state 2", "state 0 (blank)"]

    def test_a_run_with_one_visit_to_its_name_says_so(self, stack: Stack) -> None:
        """There is no range yet, and the header should not invent one."""
        window, model, controller = stack
        model.set_rules([RULE_BY_SYMBOL["N"]])
        model.step(1)
        assert model.world.max_visit_count == 1

        controller.on_heatmap(True)

        assert row_labels(window)[0] == "cells (visits: 1 so far, range(x) = x)"
        assert window.grid_view.cell_color(0, 0) == heat_ramp_color(0.0), (
            "with one count in the run every visited cell sits at the cold end"
        )

    def test_the_stats_panel_names_the_busiest_cell_only(self, stack: Stack) -> None:
        """The ramp is the run, so one number describes it.

        The panel used to explain a pinned scale and count the ramp's colours -- two rows
        for machinery that no longer exists. "Busiest cell" is both the run's history and
        the top of the scale, and it is there whether or not the ramp is on.
        """
        window, model, controller = stack
        controller.load_preset("langton")
        model.step(40)

        rows = dict(world_rows(window))
        assert rows["Busiest cell"] == f"{model.world.max_visit_count} visits"
        assert "Heat scale ends at" not in rows
        assert "Heat ramp colours" not in rows

        controller.on_heatmap(True)
        rows = dict(world_rows(window))
        assert rows["Busiest cell"] == f"{model.world.max_visit_count} visits"
        assert "Heat scale ends at" not in rows
        assert "Heat ramp colours" not in rows

    def test_the_mode_survives_a_preset_reload_and_a_clear(self, stack: Stack) -> None:
        """A viewing decision the user made, outliving the worlds that pass under it."""
        window, model, controller = stack
        controller.on_heatmap(True)

        controller.load_preset("four_corners")
        assert model.heatmap_enabled is True
        assert window.heatmap_enabled() is True

        controller.on_reset()
        assert model.heatmap_enabled is True
        assert window.heatmap_enabled() is True
        # Clear took the cells and their history with it, so the canvas is empty and
        # the scale fell back with them rather than still describing a run that no
        # longer exists.
        assert window.grid_view.painted_count() == 0
        assert model.world.max_visit_count == 0
        assert controller._heat_scale == 0
        assert row_labels(window)[0] == "cells (no visits yet)"

    def test_a_tick_that_leaves_the_busiest_cell_alone_paints_only_what_it_touched(
        self, stack: Stack
    ) -> None:
        """The journal still drives the heat map, so the incremental path survives.

        A rescale is only worth making when the top of the scale moved. When it did not,
        the frame paints the cell the ant stepped on and nothing else -- otherwise the
        obvious way to colour by history would quietly put back the cost the journal
        exists to remove.
        """
        window, model, controller = stack
        controller.load_preset("langton")
        model.step(2_000)
        controller.on_heatmap(True)
        assert model.world.touched_count > 100

        calls = _paint_spy(window)
        still_quiet = False
        for _ in range(20):
            busiest_before = model.world.max_visit_count
            calls.clear()
            model.step(1)
            if model.world.max_visit_count == busiest_before:
                still_quiet = True
                break
        assert still_quiet, "a single Langton step usually leaves the busiest cell alone"
        assert 0 < len(calls) <= 2, "one step moved one cell, and the scale did not"

    def test_a_ruleset_whose_cells_never_leave_state_zero_still_gets_a_map(
        self, stack: Stack
    ) -> None:
        """The case the dirty journal's definition of "changed" is about.

        A one-state ruleset leaves every cell in state 0 forever, so state
        colouring can show nothing at all however far the ant has been. The visit
        counts are kept anyway, and ``World.step_cell`` journals the cell regardless
        of the state it ends in -- so the heat map finds something to paint, and it is
        the top of its own scale.
        """
        window, model, controller = stack
        model.set_rules([RULE_BY_SYMBOL["N"]])
        model.step(30)

        assert model.world.touched_count == 1
        assert model.world.painted_count == 0
        assert window.grid_view.painted_count() == 0, "state colouring shows nothing"

        controller.on_heatmap(True)

        assert window.grid_view.painted_count() == 1
        assert model.world.max_visit_count == 30
        assert window.grid_view.cell_color(0, 0) == heat_ramp_color(1.0)


class TestHeatRangeFunction:
    """The ``range(x) = __`` field, end to end: typed text, validation, canvas.

    The compiler has its own file (``test_heat_range.py``) and the maths of putting a
    transformed count on the ramp lives in ``test_palette.py``. What is only visible
    here is the wiring a user leans on: that typing ``log(x)`` recolours the run
    already on screen instead of disturbing it, that a rejected expression leaves the
    canvas alone and leaves the typo in the field where it can be fixed, that the field
    ends up naming the arithmetic actually in force, that the legend says which range a
    span is being read through, and that the choice outlives the worlds scrolled under
    it -- the same contract the heat-map mode itself has.
    """

    def test_typing_a_range_recolours_the_run_it_is_already_showing(
        self, stack: Stack
    ) -> None:
        """The whole feature, and the run it must not disturb."""
        window, model, controller = stack
        controller.load_preset("langton")
        model.step(300)
        controller.on_heatmap(True)
        before = _painted_snapshot(window)
        steps_before = model.step_count
        touched_before = model.world.touched_count

        controller.on_heat_range("log(x)")

        top = model.world.max_visit_count
        assert model.heat_range.expression == "log(x)"
        assert window.heat_range_expression() == "log(x)"
        assert _painted_snapshot(window) == {
            (cell.pos_x, cell.pos_y): heat_color(cell.visit_count, top, math.log)
            for cell in model.world.touched_cells
            if cell.visit_count > 0
        }
        assert _painted_snapshot(window) != before, (
            "log(x) has to be a different picture from x, or this test is vacuous"
        )
        assert model.step_count == steps_before
        assert model.world.touched_count == touched_before

    def test_the_range_switch_is_one_pass_over_the_pattern(self, stack: Stack) -> None:
        """Rescaling the ramp must not paint every cell twice.

        A range change arrives as ``COLORS_CHANGED``, whose repaint path already walks
        every touched cell. Anything else -- the handler painting a second time, or the
        incremental journal running behind it -- doubles the cost of a keystroke on a
        big pattern.
        """
        window, model, controller = stack
        controller.load_preset("langton")
        model.step(400)
        controller.on_heatmap(True)
        visited = model.world.touched_count
        assert visited > 100

        calls = _paint_spy(window)
        controller.on_heat_range("sqrt(x)")

        assert window.grid_view.painted_count() == visited
        assert len(calls) == visited, "one pass over the pattern, no second one"

    def test_the_field_keeps_a_rejected_range_so_the_typo_can_be_fixed(
        self, stack: Stack
    ) -> None:
        """Rejection is a message, not a rewrite.

        The rule box sets the precedent: the typed text is what the user needs in order
        to correct it, and the read-only panels already say what is live. The canvas is
        left alone too -- the one way this differs from a rejected rule string, which
        arrives with a world reset because its ruleset may have half-applied.
        """
        window, model, controller = stack
        controller.load_preset("langton")
        model.step(60)
        controller.on_heatmap(True)
        before = _painted_snapshot(window)

        # Typed as a user types it: into the field, then the field reports it. The
        # point of the test is what the field reads *afterwards*, so it cannot be
        # arranged by calling the handler with the text out of thin air.
        window.heat_range_edit.setText("sqrt(y)")
        window.heat_range_applied.emit(window.heat_range_edit.text())

        assert "Rejected" in window.status_label.text()
        assert "only 'x' names the visit count" in window.status_label.text()
        assert model.heat_range.expression == "x", "the last good range is still in force"
        assert window.heat_range_expression() == "sqrt(y)", (
            "the controller never rewrites the field on a rejection -- that text is "
            "what the user has to fix"
        )
        assert _painted_snapshot(window) == before

    def test_an_unknowable_range_is_rejected_before_it_can_cool_the_map(
        self, stack: Stack
    ) -> None:
        """Arithmetic that compiles but cannot be evaluated here.

        ``log(x - 8)`` on a run whose busiest cell has 8 visits is legal Python and a
        useless map: every cell it cannot answer for drops to the cold end, which reads
        as a quiet pattern rather than a broken formula. Catching it at the field is
        what turns that into a sentence.
        """
        window, model, controller = stack
        controller.load_preset("langton")
        model.step(60)
        controller.on_heatmap(True)
        before = _painted_snapshot(window)

        controller.on_heat_range("log(x - 8)")

        assert "Rejected" in window.status_label.text()
        assert "the map would go cold" in window.status_label.text()
        assert model.heat_range.expression == "x"
        assert _painted_snapshot(window) == before


    def test_the_field_reports_the_arithmetic_the_canvas_is_running(
        self, stack: Stack
    ) -> None:
        """The caret is what everyone types; the canonical spelling is what runs.

        Rewriting the field is reserved for a range the controller itself installed --
        here -- and is what keeps the panel from showing ``x^2`` over a canvas coloured
        by something the user never wrote.
        """
        window, model, controller = stack
        controller.load_preset("langton")
        model.step(40)
        controller.on_heatmap(True)

        controller.on_heat_range("  x^2  ")

        assert model.heat_range.expression == "x**2"
        assert window.heat_range_expression() == "x**2"
        assert "Heat range set to range(x) = x**2" in window.status_label.text()

    def test_an_unchanged_range_says_so_and_repaints_nothing(self, stack: Stack) -> None:
        """A focus-out on a field nobody edited is not a recolouring."""
        window, model, controller = stack
        controller.load_preset("langton")
        model.step(120)
        controller.on_heatmap(True)
        controller.on_heat_range("sqrt(x)")

        calls = _paint_spy(window)
        controller.on_heat_range("sqrt(x)")

        assert calls == []
        assert "already range(x) = sqrt(x)" in window.status_label.text()

    def test_the_legend_names_the_range_the_span_is_read_through(
        self, stack: Stack
    ) -> None:
        """``1-57`` over ``x`` and over ``log(x)`` are two different maps.

        A header naming only the counts would describe neither of them, so the span and
        the function travel together -- the read-only counterpart of the field, and the
        place a rejected edit can be checked against.
        """
        window, model, controller = stack
        controller.load_preset("rlr")
        model.step(60)
        controller.on_heatmap(True)
        top = model.world.max_visit_count
        assert top > 1

        controller.on_heat_range("pow(x, 0.25)")

        assert row_labels(window)[0] == (
            f"cells (visits: 1-{top}, coldest to hottest, range(x) = pow(x, 0.25))"
        )
        # And back off, the legend goes back to the state ramp with the range out of it.
        controller.on_heatmap(False)
        assert state_rows(window) == ["state 1", "state 2", "state 0 (blank)"]

    def test_the_range_survives_a_preset_reload_a_rule_edit_and_a_clear(
        self, stack: Stack
    ) -> None:
        """The same lifetime as the mode and the picked colours: it is a viewing choice.

        Rewriting it whenever the world changes would make the field untypeable during
        a run -- and the field is where the choice lives, so the field follows the model
        rather than the other way round.
        """
        window, model, controller = stack
        controller.on_heatmap(True)
        controller.on_heat_range("sqrt(x)")

        controller.load_preset("four_corners")
        model.step(50)
        assert model.heat_range.expression == "sqrt(x)"
        assert window.heat_range_expression() == "sqrt(x)"
        top = model.world.max_visit_count
        assert _painted_snapshot(window) == {
            (cell.pos_x, cell.pos_y): heat_color(cell.visit_count, top, math.sqrt)
            for cell in model.world.touched_cells
            if cell.visit_count > 0
        }

        controller.on_rule_string("LR")
        assert model.heat_range.expression == "sqrt(x)"
        controller.on_reset()
        assert model.heat_range.expression == "sqrt(x)"
        assert window.heat_range_expression() == "sqrt(x)"

    def test_the_range_field_arrives_with_the_heat_map_and_leaves_with_it(
        self, stack: Stack
    ) -> None:
        """A scale for a ramp that is not being drawn is a field that can only confuse."""
        window, model, controller = stack
        assert window.heat_range_visible() is False, "the stack starts with the map off"

        controller.on_heatmap(True)
        assert window.heat_range_visible() is True

        controller.on_heatmap(False)
        assert window.heat_range_visible() is False
        assert window.heat_range_expression() == model.heat_range.expression


def _paint_spy(window: MainWindow) -> list[tuple[str, tuple[int, int]]]:
    """Records every grid paint/clear, still letting the real one happen.

    Both paint entry points are watched, because which one the controller uses is
    a display decision rather than a fact about the tick: ``set_cell`` for state
    colouring (where state 0 means remove the item) and ``paint_cell`` for the heat
    map (where a visited cell sitting in state 0 still gets an item). The count
    these tests care about is the number of cells one tick revisited, whichever
    name it arrived under.
    """
    calls: list[tuple[str, tuple[int, int]]] = []
    view = window.grid_view
    for name in ("set_cell", "paint_cell", "clear_cell"):
        real = getattr(view, name)

        def wrapper(x, y, *rest, _name=name, _real=real, **kwargs):
            calls.append((_name, (x, y)))
            return _real(x, y, *rest, **kwargs)

        setattr(view, name, wrapper)
    return calls


def _painted_snapshot(window: MainWindow) -> dict[tuple[int, int], str]:
    """Every cell the canvas holds, with the colour it is drawn in."""
    grid = window.grid_view
    return {pos: grid.cell_color(*pos) for pos in list(grid._items)}


def _swatch_widget(window: MainWindow, label: str) -> QWidget:
    """The swatch widget in the legend row labelled *label*.

    `swatch_by_label` above returns the stylesheet, which is what a legend-truth
    test wants; this returns the widget itself, which is what has to be clicked.
    """
    for row in window.color_rows.children():
        if not isinstance(row, QWidget):
            continue
        text = row.findChild(QLabel)
        if text is not None and text.text() == label:
            swatch = row.findChild(QFrame, "colorSwatch")
            assert swatch is not None, f"row {label!r} has no swatch"
            return swatch
    raise AssertionError(f"no legend row labelled {label!r}")


def _rows(window: MainWindow) -> list[QWidget]:
    """Legend rows, in the order shown.

    The parent's child list rather than the layout's slots: rows that leaked out
    of the layout but stayed alive are exactly what a layout-based read misses.
    """
    return [
        child
        for child in window.color_rows.children()
        if isinstance(child, QWidget) and child.findChild(QLabel) is not None
    ]


def row_labels(window: MainWindow) -> list[str]:
    return [row.findChild(QLabel).text() for row in _rows(window)]


def state_rows(window: MainWindow) -> list[str]:
    """The cell-colour rows, between the "cells" header and the ant header."""
    labels = row_labels(window)
    ant_header = next(i for i, label in enumerate(labels) if label.startswith("ant heads"))
    return labels[labels.index("cells") + 1:ant_header]


def ant_rows(window: MainWindow) -> list[str]:
    return [label for label in row_labels(window) if label.startswith(ANT_LABEL_PREFIXES)]


def swatch_by_label(window: MainWindow) -> dict[str, str]:
    """label -> that row's stylesheet, for the rows that have a swatch."""
    return {
        row.findChild(QLabel).text(): row.findChild(QFrame, "colorSwatch").styleSheet()
        for row in _rows(window)
        if row.findChild(QFrame, "colorSwatch") is not None
    }


def _swatch_hex(stylesheet: str) -> str:
    start = stylesheet.index("#")
    return stylesheet[start:start + 7]


def world_rows(window: MainWindow) -> list[tuple[str, str]]:
    """(label, value) pairs in the Stats panel's World section, top to bottom."""
    return _grid_rows(window, "worldStats")


def selected_ant_rows(window: MainWindow) -> list[tuple[str, str]]:
    """(label, value) pairs in the Stats panel's selected-ant section."""
    return _grid_rows(window, "antStats")


def _grid_rows(window: MainWindow, object_name: str) -> list[tuple[str, str]]:
    """Read one Stats section back out of its grid, in display order.

    Same reason the legend rows are read from the view: the panel's contents are
    the contract, and the controller's own row-builder is an implementation
    detail a test should not be tied to.
    """
    container = window.findChild(QWidget, object_name)
    grid = container.layout()
    rows: dict[int, list[str]] = {}
    for index in range(grid.count()):
        widget = grid.itemAt(index).widget()
        if widget is None:
            continue
        row, column, _, _ = grid.getItemPosition(index)
        rows.setdefault(row, ["", ""])[column] = widget.text()
    return [(values[0], values[1]) for _, values in sorted(rows.items())]


def ant_choices(window: MainWindow) -> list[tuple[str, int]]:
    """(label, ant id) entries in the Stats panel's ant dropdown."""
    combo = window.ant_select_combo
    return [(combo.itemText(index), int(combo.itemData(index))) for index in range(combo.count())]
