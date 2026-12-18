"""Tests for MainWindow: widgets exist, defaults are sane, signals fire.

Nothing here asserts anything about ants or rules -- the window knows only that
buttons were pressed and that someone handed it strings to display.

The one thing that did change with the Visitor engine: the AntType combo's item
data is now a *visitor* class name rather than a rule table, and the Rules panel
has an editable input plus an apply button, because the model validates rule
strings on commit rather than the widget filtering characters.

The Stats panel is now an ant dropdown above two vertical label/value lists --
the world's numbers, then the selected ant's. The tests read those rows back out
of the layout, because the complaint the new shape answers (labels cut off,
numbers unreadable without scrolling) is only visible in what the panel shows.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtWidgets import QFrame, QGroupBox, QLabel, QWidget

from model.presets import PRESETS
from utility.color_keys import ColorKey
from view.main_window import MainWindow

PRESET_NAMES = [(p.key, p.label) for p in PRESETS]


@pytest.fixture()
def window(qtbot) -> MainWindow:
    widget = MainWindow(preset_names=PRESET_NAMES)
    qtbot.addWidget(widget)
    return widget


class TestConstruction:
    def test_title(self, window: MainWindow) -> None:
        assert "Ant Lab" in window.windowTitle()

    @pytest.mark.parametrize(
        "attr",
        [
            "preset_combo",
            "play_button",
            "pause_button",
            "stop_button",
            "step_button",
            "reset_button",
            "steps_spin",
            "step_count_label",
            "ant_type_combo",
            "facing_combo",
            "x_spin",
            "y_spin",
            "add_ant_button",
            "ant_select_combo",
            "stats_scroll",
            "world_stats",
            "ant_stats",
            "grid_view",
            "rule_input",
            "apply_rule_button",
            "grammar_label",
            "rules_text",
            "color_rows",
            "color_picker",
            "reset_colors_button",
            "heatmap_check",
            "heat_range_row",
            "heat_range_edit",
            "zoom_in_button",
            "zoom_out_button",
            "zoom_label",
            "status_label",
        ],
    )
    def test_every_mocked_panel_has_a_widget(self, window: MainWindow, attr: str) -> None:
        assert getattr(window, attr) is not None

    def test_preset_combo_holds_key_as_item_data(self, window: MainWindow) -> None:
        keys = [window.preset_combo.itemData(i) for i in range(window.preset_combo.count())]
        assert keys == [p.key for p in PRESETS]

    def test_transport_defaults_before_running(self, window: MainWindow) -> None:
        """At rest: Play and Step work, Pause and Stop do not."""
        assert window.play_button.isEnabled()
        assert window.step_button.isEnabled()
        assert not window.pause_button.isEnabled()
        assert not window.stop_button.isEnabled()

    def test_steps_spin_starts_at_one(self, window: MainWindow) -> None:
        assert window.steps_spin.value() == 1

    def test_step_counter_starts_at_zero(self, window: MainWindow) -> None:
        assert window.step_count_label.text() == "t=0"

    def test_coordinate_spins_allow_negative_positions(self, window: MainWindow) -> None:
        """The world is unbounded, so the Ant Placer must accept negative cells."""
        assert window.x_spin.minimum() < 0
        assert window.y_spin.minimum() < 0

    def test_the_rules_input_starts_empty(self, window: MainWindow) -> None:
        """The controller loads the live ruleset into it; the view invents none."""
        assert window.rule_input.toPlainText() == ""


class TestSetters:
    def test_set_running_locks_play_and_unlocks_pause(self, window: MainWindow) -> None:
        window.set_running(True)
        assert not window.play_button.isEnabled()
        assert window.pause_button.isEnabled()
        assert window.stop_button.isEnabled()
        assert not window.step_button.isEnabled()

    def test_set_running_false_restores_the_rest_state(self, window: MainWindow) -> None:
        window.set_running(True)
        window.set_running(False)
        assert window.play_button.isEnabled()
        assert not window.pause_button.isEnabled()

    def test_set_status(self, window: MainWindow) -> None:
        window.set_status("hello")
        assert window.status_label.text() == "hello"

    def test_a_long_status_message_does_not_widen_the_window(
        self, window: MainWindow, qtbot
    ) -> None:
        """Preset notes are prose, some of them ~470 characters long.

        An unwrapped QLabel reports a minimumSizeHint as wide as its entire text,
        and a box layout promotes that to the window's minimum width -- so loading
        a preset used to blow the window out to several thousand pixels wide and
        leave it impossible to shrink. The status label must wrap instead of push.
        """
        longest_note = max((preset.note for preset in PRESETS if preset.note), key=len)
        window.set_status(longest_note)
        window.resize(1100, 720)
        window.show()
        qtbot.waitForWindowShown(window)

        assert window.status_label.hasHeightForWidth()
        assert window.status_label.minimumSizeHint().width() < 1100
        assert window.minimumSizeHint().width() <= 1100

    def test_set_world_stats_lists_one_label_and_one_value_per_line(
        self, window: MainWindow
    ) -> None:
        """The panel is a vertical list, not a table.

        It used to be a four-column QTableWidget -- ant, facing, pos, steps --
        inside a column barely 220 pixels wide, and every header and cell came
        out truncated. Reading it meant scrolling sideways and guessing at
        fragments, which is what this shape replaces.
        """
        window.set_world_stats([("Steps", "120"), ("Visited cells", "43"), ("L moves", "7")])
        assert _stat_rows(window.world_stats) == [
            ("Steps", "120"),
            ("Visited cells", "43"),
            ("L moves", "7"),
        ]

    def test_set_step_display_does_not_disturb_the_batch_spinner(self, window: MainWindow) -> None:
        """The Steps box is batch size; the counter has its own label."""
        window.set_step_display(900)
        assert window.step_count_label.text() == "t=900"
        assert window.steps_spin.value() == 1

    def test_set_rule_text_and_set_rule_string_are_different_boxes(
        self, window: MainWindow
    ) -> None:
        """One is read-only derived display, the other is the user's input.

        They must stay separate widgets: on a rejected rule string the
        controller refreshes the read-only box to show the ruleset still in
        force while leaving the user's bad input alone so they can fix it.
        """
        window.set_rule_text("derived: 0:R  1:L")
        window.set_rule_string("RLLL")
        assert window.rules_text.toPlainText() == "derived: 0:R  1:L"
        assert window.rule_input.toPlainText() == "RLLL"
        assert window.rules_text.isReadOnly()
        assert not window.rule_input.isReadOnly()

    def test_set_grammar_hint(self, window: MainWindow) -> None:
        window.set_grammar_hint("Normal accepts L R (exactly 2 rules).")
        assert "exactly 2 rules" in window.grammar_label.text()

    def test_set_ant_types_stores_the_visitor_name_as_item_data(self, window: MainWindow) -> None:
        window.set_ant_types(
            [("Normal", "NormalAntHeadVisitor"), ("Colour", "ColorAntHeadVisitor")]
        )
        assert [
            window.ant_type_combo.itemData(i) for i in range(2)
        ] == ["NormalAntHeadVisitor", "ColorAntHeadVisitor"]

    def test_set_ant_types_selects_the_requested_visitor(self, window: MainWindow) -> None:
        window.set_ant_types(
            [("Normal", "NormalAntHeadVisitor"), ("Colour", "ColorAntHeadVisitor")],
            current="ColorAntHeadVisitor",
        )
        assert window.ant_type_combo.currentData() == "ColorAntHeadVisitor"

    def test_set_ant_types_does_not_emit_selection_signals(self, window: MainWindow, qtbot) -> None:
        """Programmatic repopulation must not be mistaken for a user choice."""
        with qtbot.assertNotEmitted(window.ant_type_selected):
            window.set_ant_types([("Normal", "NormalAntHeadVisitor")])

    def test_set_facings_stores_the_direction_index(self, window: MainWindow) -> None:
        window.set_facings([("Up", 0), ("Right", 1), ("Down", 2), ("Left", 3)], current=2)
        assert window.facing_combo.currentData() == 2

    def test_set_facings_does_not_emit(self, window: MainWindow, qtbot) -> None:
        with qtbot.assertNotEmitted(window.place_ant_requested):
            window.set_facings([("Up", 0)], current=0)

    def test_set_ant_stats_lists_the_selected_ant_s_numbers(
        self, window: MainWindow
    ) -> None:
        window.set_ant_stats(
            [("Position", "3, -4"), ("Facing", "left"), ("Moves", "11"), ("L moves", "6")]
        )
        assert _stat_rows(window.ant_stats) == [
            ("Position", "3, -4"),
            ("Facing", "left"),
            ("Moves", "11"),
            ("L moves", "6"),
        ]

    def test_stat_rows_are_reused_between_ticks(self, window: MainWindow) -> None:
        """The controller refreshes both sections on every single tick.

        Same QLabels carrying new numbers is what keeps that cheap enough to run
        sixty times a second; a panel that rebuilt its labels per tick would
        spend more time creating widgets than showing numbers.
        """
        window.set_world_stats([("Steps", "1"), ("Visited cells", "2")])
        before = window.world_stats.findChildren(QLabel)
        window.set_world_stats([("Steps", "2"), ("Visited cells", "4")])
        after = window.world_stats.findChildren(QLabel)

        assert [label.text() for label in after] == ["Steps", "2", "Visited cells", "4"]
        assert after == before  # identical widgets, not a freshly built set

    def test_replacing_the_rows_hides_what_no_longer_belongs(
        self, window: MainWindow, qtbot, qapp
    ) -> None:
        """A longer ruleset means more tally rows, so the rows change shape live.

        What the panel must never do is keep showing a row it has dropped -- the
        Colors panel had exactly that bug, rows out of the layout but still alive
        and painting. The Stats panel no longer answers a dropped row by
        destroying it, because that teardown reparented a widget that was on
        screen and made Qt treat it as a window of its own; the contract is now
        "off the grid and off the screen, still a child, ready to come back".
        """
        window.set_world_stats(
            [("Steps", "1"), ("cells in state 0", "3"), ("cells in state 1", "9")]
        )
        window.show()
        qtbot.waitForWindowShown(window)
        qapp.processEvents()

        dropped = _stat_name_labels(window.world_stats)["cells in state 1"]
        window.set_world_stats([("Steps", "1")])
        qapp.processEvents()

        assert [label for label, _ in _stat_rows(window.world_stats)] == ["Steps"]
        assert dropped.isVisible() is False
        assert window.world_stats.layout().indexOf(dropped) == -1
        assert dropped.parent() is window.world_stats

    def test_a_changing_row_set_keeps_the_rows_that_stay(
        self, window: MainWindow
    ) -> None:
        """The state tally rows flicker during a run, so rows must survive it.

        `cells in state n` is listed only for states some cell currently holds.
        A stay rule (N) returns cells to blank on almost every step, so which
        states are occupied changes almost every tick -- and rebuilding the whole
        panel on each flicker cost more per tick than the step it reported, which
        is what made an N ruleset run at a quarter of an L/R ruleset's tick rate.
        """
        window.set_world_stats(
            [("Steps", "1"), ("cells in state 1", "3"), ("Visited cells", "9")]
        )
        before = _stat_name_labels(window.world_stats)

        window.set_world_stats(
            [("Steps", "2"), ("Visited cells", "9"), ("cells in state 2", "4")]
        )
        after = _stat_name_labels(window.world_stats)

        assert before["Steps"] is after["Steps"]          # same widget, new number
        assert before["Visited cells"] is after["Visited cells"]
        assert "cells in state 1" not in after
        assert "cells in state 2" in after
        assert _stat_rows(window.world_stats) == [
            ("Steps", "2"),
            ("Visited cells", "9"),
            ("cells in state 2", "4"),
        ]

    def test_a_row_joining_in_the_middle_re_lays_out_the_panel(
        self, window: MainWindow
    ) -> None:
        """Rows appear and leave in the middle, so positions cannot be append-only."""
        window.set_world_stats([("Steps", "1"), ("cells in state 1", "3"), ("Visited cells", "9")])
        window.set_world_stats(
            [
                ("Steps", "2"),
                ("cells in state 1", "3"),
                ("cells in state 2", "4"),
                ("Visited cells", "9"),
            ]
        )

        assert _stat_rows(window.world_stats) == [
            ("Steps", "2"),
            ("cells in state 1", "3"),
            ("cells in state 2", "4"),
            ("Visited cells", "9"),
        ]

    def test_dropping_a_row_leaves_no_blank_row_of_height_behind(
        self, window: MainWindow
    ) -> None:
        """A dropped row's minimum height must go with it, or the panel gaps."""
        grid = window.world_stats.layout()
        window.set_world_stats(
            [("Steps", "1"), ("cells in state 0", "3"), ("cells in state 1", "9")]
        )
        heights_when_three = [grid.rowMinimumHeight(row) for row in range(3)]
        assert all(height > 0 for height in heights_when_three)

        window.set_world_stats([("Steps", "1")])

        assert grid.rowMinimumHeight(0) > 0
        assert [grid.rowMinimumHeight(row) for row in (1, 2)] == [0, 0]

    def test_a_flickering_row_set_reuses_the_rows_that_return(
        self, window: MainWindow
    ) -> None:
        """`cells in state n` leaves and comes back on almost every tick.

        A row that returns is the *same* two widgets, which is what turns that
        flicker from four QLabels built and destroyed per tick into two flags
        flipped -- and it is why a stay-rule run no longer pays more to report a
        step than the step costs.
        """
        window.set_world_stats(
            [("Steps", "1"), ("cells in state 1", "3"), ("Visited cells", "9")]
        )
        before = _stat_name_labels(window.world_stats)["cells in state 1"]

        window.set_world_stats([("Steps", "2"), ("Visited cells", "9")])
        assert "cells in state 1" not in _stat_name_labels(window.world_stats)

        window.set_world_stats(
            [("Steps", "3"), ("cells in state 1", "5"), ("Visited cells", "9")]
        )
        assert _stat_name_labels(window.world_stats)["cells in state 1"] is before

    def test_a_hundred_flickers_build_no_extra_widgets(self, window: MainWindow) -> None:
        """The cost the old teardown paid: one row out and one row in, per tick.

        The widgets the panel ends up holding are bounded by the labels the two
        row sets can name -- four rows, eight labels -- and not by how many ticks
        swapped between them. A departing row is hidden and kept rather than
        unparented and destroyed, which is also what stopped it becoming a window.
        """
        with_one = [("Steps", "1"), ("cells in state 1", "3"), ("Visited cells", "9")]
        with_two = [("Steps", "2"), ("cells in state 2", "4"), ("Visited cells", "9")]

        def held() -> int:
            return len(window.world_stats.findChildren(QLabel))

        window.set_world_stats(with_one)
        assert held() == 6, "three rows, one label and one value each"

        window.set_world_stats(with_two)
        named_by_both_sets = held()
        assert named_by_both_sets == 8, (
            "the two sets name four rows between them: Steps, Visited cells, "
            "and one state tally each"
        )

        for _ in range(30):
            window.set_world_stats(with_one)
            window.set_world_stats(with_two)

        assert held() == named_by_both_sets

    def test_no_stats_row_is_ever_a_top_level_widget(self, window: MainWindow) -> None:
        """A parentless widget is a *window* in Qt, and this panel never makes one.

        Rows are created as children of their section and leave by hiding, so the
        Stats panel cannot hand the window system a top-level surface while a run
        reshuffles its tallies -- the pop-ups a resting mouse used to catch.
        """
        rows = [("Steps", "1"), ("cells in state 1", "3"), ("Visited cells", "9")]
        window.set_world_stats(rows)
        window.set_world_stats([("Steps", "2"), ("Visited cells", "9")])
        window.set_world_stats(rows)
        window.set_ant_stats(_ant_rows())

        stat_labels = [
            label
            for label in window.findChildren(QLabel)
            if label.objectName() in {"statName", "statValue"}
        ]
        assert stat_labels, "the sections should be holding rows by now"
        assert [label for label in stat_labels if label.parent() is None] == []

    def test_world_rows_sit_above_the_selected_ant_s_rows(
        self, window: MainWindow, qtbot, qapp
    ) -> None:
        """World stats first, then one ant's, both read straight down the panel."""
        window.set_world_stats(_world_rows())
        window.set_ant_stats(_ant_rows())
        window.resize(1100, 720)
        window.show()
        qtbot.waitForWindowShown(window)
        qapp.processEvents()

        stats = window.findChild(QGroupBox, "statsGroup")
        # isAncestorOf, not parent(): both sections live in the body widget the
        # Stats group scrolls, one level down.
        assert stats.isAncestorOf(window.world_stats)
        assert stats.isAncestorOf(window.ant_stats)
        assert window.ant_select_combo.y() < window.world_stats.y() < window.ant_stats.y()

    def test_a_short_window_scrolls_the_stats_instead_of_clipping_them(
        self, window: MainWindow, qtbot, qapp
    ) -> None:
        """How many rows there are is the ruleset's decision, not the view's.

        Laid out inline, that list of rows goes into the column's minimum height
        and the window stops being shrinkable -- and when it is squeezed anyway,
        the rows lose height and the text clips. Inside a scroll area the rows
        keep the height they ask for and the panel scrolls.
        """
        window.set_world_stats(_long_world_rows())
        window.set_ant_stats(_ant_rows())
        window.resize(1100, 380)
        window.show()
        qtbot.waitForWindowShown(window)
        qapp.processEvents()

        assert window.stats_scroll.verticalScrollBar().maximum() > 0
        # Horizontal scrolling stays off: the rows never need it.
        policy = window.stats_scroll.horizontalScrollBarPolicy()
        assert policy == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        for container in (window.world_stats, window.ant_stats):
            for label in container.findChildren(QLabel):
                assert label.height() >= label.sizeHint().height()
                assert label.width() >= label.sizeHint().width()

    def test_no_stat_row_is_clipped_at_the_default_window_size(
        self, window: MainWindow, qtbot, qapp
    ) -> None:
        """Every label and every number has to arrive whole.

        This is the complaint the panel exists to answer. The old table stretched
        four columns across the narrow left pane and cut both its headers and its
        cells off, and scrolling sideways did not help because all four columns
        were already on screen -- just truncated.
        """
        window.set_world_stats(_world_rows())
        window.set_ant_stats(_ant_rows())
        window.resize(1100, 720)
        window.show()
        qtbot.waitForWindowShown(window)
        qapp.processEvents()

        labels = window.world_stats.findChildren(QLabel) + window.ant_stats.findChildren(QLabel)
        assert labels, "the stats sections should be holding rows by now"
        for label in labels:
            assert label.width() >= label.sizeHint().width()
            assert label.height() >= label.sizeHint().height()

    def test_set_ant_choices_stores_the_ant_id_as_item_data(self, window: MainWindow) -> None:
        window.set_ant_choices([("NormalAntHead #0", 0), ("NormalAntHead #1", 1)])
        assert [window.ant_select_combo.itemText(i) for i in range(2)] == [
            "NormalAntHead #0",
            "NormalAntHead #1",
        ]
        assert [window.ant_select_combo.itemData(i) for i in range(2)] == [0, 1]

    def test_set_ant_choices_selects_the_requested_ant(self, window: MainWindow) -> None:
        window.set_ant_choices([("NormalAntHead #0", 0), ("NormalAntHead #1", 7)], current=7)
        assert window.ant_select_combo.currentData() == 7

    def test_set_ant_choices_does_not_emit_a_selection(self, window: MainWindow, qtbot) -> None:
        """The dropdown is refilled on every tick; that is not the user choosing."""
        with qtbot.assertNotEmitted(window.ant_selected):
            window.set_ant_choices([("NormalAntHead #0", 0)], current=0)

    def test_set_color_rows_is_repeatable_without_leaking_widgets(self, window: MainWindow) -> None:
        for _ in range(5):
            window.set_color_rows([("state 1", "#ff0000", ColorKey.state(1))])
        # Row widgets, not layout slots: the layout also holds the trailing
        # spacer that keeps the rows from stretching, and counting slots makes
        # this test about an implementation detail it cannot see.
        assert len(_color_rows(window)) == 1
        assert _color_row_labels(window) == ["state 1"]

    def test_set_color_rows_can_be_called_before_show(self, window: MainWindow) -> None:
        """The controller refreshes during construction, before show()."""
        window.set_color_rows(
            [
                ("state 1", "#ff0000", ColorKey.state(1)),
                ("state 2", "#00ff00", ColorKey.state(2)),
            ]
        )
        assert len(_color_rows(window)) == 2

    def test_rebuilding_the_legend_leaves_no_rows_behind(
        self, window: MainWindow, qtbot, qapp
    ) -> None:
        """Rows must be destroyed when rebuilt, not just unhooked from the layout.

        The panel used to be a stack of bare QHBoxLayouts, and `takeAt()` cannot
        destroy one: a QLayout is not a QObject, so the QLabels and swatches it
        created survived every rebuild -- still visible, parked at the panel's
        origin at the layout's default size. Every rebuild drew a fresh set on top
        of the last, which is what made the labels overlap. Unhooking them from
        the layout is not enough; they must leave the parent's child list
        immediately, because the controller rebuilds this panel several times
        before the event loop ever runs.
        """
        window.set_color_rows(
            [
                ("state 1", "#ff0000", ColorKey.state(1)),
                ("state 2", "#00ff00", ColorKey.state(2)),
            ]
        )
        window.show()
        qtbot.waitForWindowShown(window)
        window.set_color_rows([("state 1", "#ff0000", ColorKey.state(1))])
        qapp.processEvents()

        assert _color_row_labels(window) == ["state 1"]

    def test_legend_rows_never_overlap(self, window: MainWindow, qtbot, qapp) -> None:
        """Every row must get its own space, at the height it asked for.

        This fails against both halves of the bug: leaked rows piled up at the
        panel's origin, and an inline legend squeezed by the Rules and Zoom
        panels resolved the competition by shrinking rows below their content
        height, so labels printed straight through each other. Inside a scroll
        area the rows keep their height and the panel scrolls instead.
        """
        entries = _long_legend()
        window.set_color_rows(entries)
        window.resize(1100, 720)
        window.show()
        qtbot.waitForWindowShown(window)
        qapp.processEvents()

        rows = _color_rows(window)
        assert len(rows) == len(entries)
        for row in rows:
            assert row.height() >= row.sizeHint().height()
        for index, first in enumerate(rows):
            for second in rows[index + 1:]:
                assert not first.geometry().intersects(second.geometry())

    def test_a_long_legend_scrolls_instead_of_squeezing_the_column(
        self, window: MainWindow, qtbot, qapp
    ) -> None:
        """The legend's length is not the view's choice -- the ruleset decides the
        state rows and the user decides the ant rows -- so the panel has to absorb
        arbitrarily many rows without starving its neighbours or squashing its
        own. Hence the scroll area: the panel scrolls, the rows do not shrink.
        """
        window.set_color_rows(_long_legend(rows=24))
        window.resize(1100, 420)
        window.show()
        qtbot.waitForWindowShown(window)
        qapp.processEvents()

        assert window.color_scroll.verticalScrollBar().maximum() > 0
        for row in _color_rows(window):
            assert row.height() >= row.sizeHint().height()
        # Rules shares the column and is still on screen beside it.
        assert window.findChild(QGroupBox, "rulesGroup").isVisible()
        # Zoom is no longer part of this column at all -- it floats over the
        # canvas -- which is the space the legend grew into.
        assert window.findChild(QGroupBox, "zoomGroup") is None

    def test_header_rows_get_height_and_the_row_below_them(
        self, window: MainWindow, qtbot, qapp
    ) -> None:
        """A row with no swatch is a section header, and it still needs its own
        space. Adding its label to the row but not to the row's layout leaves the
        label at the layout's default geometry, drawing over the row below."""
        window.set_color_rows([("cells", "", None), ("state 1", "#ff0000", ColorKey.state(1))])
        window.show()
        qtbot.waitForWindowShown(window)
        qapp.processEvents()

        header, state = _color_rows(window)
        # objectName, not type: QLabel *is* a QFrame in Qt, so findChild(QFrame)
        # finds the header's own label and proves nothing.
        assert header.findChild(QFrame, "colorSwatch") is None
        assert state.findChild(QFrame, "colorSwatch") is not None
        assert header.findChild(QLabel).text() == "cells"
        assert header.height() >= header.sizeHint().height() > 0
        assert not header.geometry().intersects(state.geometry())

    def test_the_colors_panel_fills_the_bottom_of_its_column(
        self, window: MainWindow, qtbot, qapp
    ) -> None:
        """The legend takes the column's leftover height instead of hugging its rows.

        It used to end at its own content: a stretch spacer at the bottom of the
        column won the fight for the slack, and the scroll area was capped to its
        rows on top of that. The result was a four-row legend in a 720px window
        drawing itself a scrollbar for the few pixels it could not fit -- with a
        hundred pixels of empty column sitting directly underneath it.
        """
        window.set_color_rows(
            [
                ("cells", "", None),
                ("state 1", "#ff0000", ColorKey.state(1)),
                ("state 2", "#00ff00", ColorKey.state(2)),
                ("state 0 (blank)", "#ffffff", ColorKey.blank()),
            ]
        )
        window.resize(1100, 720)
        window.show()
        qtbot.waitForWindowShown(window)
        qapp.processEvents()

        colors = window.findChild(QGroupBox, "colorsGroup")
        column = colors.parentWidget()
        # Only the column's own bottom margin may sit below the panel.
        assert column.height() - colors.geometry().bottom() <= 12
        # A legend shorter than the room it is given must not scroll.
        assert window.color_scroll.verticalScrollBar().maximum() == 0

    def test_filling_the_column_does_not_stretch_the_rows_into_bands(
        self, window: MainWindow, qtbot, qapp
    ) -> None:
        """The extra height belongs at the bottom of the legend, not in the rows.

        Growing the panel without a trailing spacer makes QVBoxLayout share the
        slack out between the rows, and a two-row legend turns into two fat bands
        with a 16px swatch stranded in the middle of each one.
        """
        entries = [
            ("cells", "", None),
            ("state 1", "#ff0000", ColorKey.state(1)),
            ("state 0 (blank)", "#ffffff", ColorKey.blank()),
        ]
        window.set_color_rows(entries)
        window.resize(1100, 720)
        window.show()
        qtbot.waitForWindowShown(window)
        qapp.processEvents()

        rows = _color_rows(window)
        assert len(rows) == len(entries)
        # The panel really is taller than the legend it holds...
        assert window.color_scroll.height() > sum(row.sizeHint().height() for row in rows)
        # ...while every row is still exactly the height it asked for.
        for row in rows:
            assert row.sizeHint().height() <= row.height() <= row.sizeHint().height() + 1

    def test_the_colors_panel_grows_when_the_window_grows(
        self, window: MainWindow, qtbot, qapp
    ) -> None:
        """More window must mean more legend, not more empty column."""
        window.set_color_rows(_long_legend(rows=10))
        window.resize(1100, 480)
        window.show()
        qtbot.waitForWindowShown(window)
        qapp.processEvents()
        short = window.findChild(QGroupBox, "colorsGroup").height()

        window.resize(1100, 900)
        qapp.processEvents()
        tall = window.findChild(QGroupBox, "colorsGroup").height()

        assert tall > short

    def test_set_zoom_display(self, window: MainWindow) -> None:
        window.set_zoom_display(1.25)
        assert window.zoom_label.text() == "125%"


class TestIntentSignals:
    def test_play_emits_start(self, window: MainWindow, qtbot) -> None:
        with qtbot.waitSignal(window.start_requested, timeout=500):
            qtbot.mouseClick(window.play_button, Qt.MouseButton.LeftButton)

    def test_pause_emits_pause(self, window: MainWindow, qtbot) -> None:
        window.set_running(True)
        with qtbot.waitSignal(window.pause_requested, timeout=500):
            qtbot.mouseClick(window.pause_button, Qt.MouseButton.LeftButton)

    def test_stop_emits_stop(self, window: MainWindow, qtbot) -> None:
        window.set_running(True)
        with qtbot.waitSignal(window.stop_requested, timeout=500):
            qtbot.mouseClick(window.stop_button, Qt.MouseButton.LeftButton)

    def test_disabled_transport_buttons_stay_silent(self, window: MainWindow, qtbot) -> None:
        """Pause/Stop are disabled at rest, and a disabled button must not emit
        when clicked -- otherwise the controller reacts to a phantom stop."""
        with qtbot.assertNotEmitted(window.pause_requested):
            qtbot.mouseClick(window.pause_button, Qt.MouseButton.LeftButton)
        with qtbot.assertNotEmitted(window.stop_requested):
            qtbot.mouseClick(window.stop_button, Qt.MouseButton.LeftButton)

    def test_step_emits_step(self, window: MainWindow, qtbot) -> None:
        with qtbot.waitSignal(window.step_requested, timeout=500):
            qtbot.mouseClick(window.step_button, Qt.MouseButton.LeftButton)

    def test_reset_emits_reset(self, window: MainWindow, qtbot) -> None:
        with qtbot.waitSignal(window.reset_requested, timeout=500):
            qtbot.mouseClick(window.reset_button, Qt.MouseButton.LeftButton)

    def test_steps_spin_forwards_its_value(self, window: MainWindow, qtbot) -> None:
        with qtbot.waitSignal(window.steps_per_tick_changed, timeout=500) as blocker:
            window.steps_spin.setValue(50)
        assert blocker.args == [50]

    def test_apply_forwards_the_raw_text_including_whitespace(
        self, window: MainWindow, qtbot
    ) -> None:
        """The view does not sanitise. `normalize` in the model strips
        whitespace, and a view that trimmed first would hide the difference."""
        window.set_rule_string("L R\n")
        with qtbot.waitSignal(window.rule_string_applied, timeout=500) as blocker:
            qtbot.mouseClick(window.apply_rule_button, Qt.MouseButton.LeftButton)
        assert blocker.args == ["L R\n"]

    def test_apply_forwards_a_macro_rule_string_verbatim(
        self, window: MainWindow, qtbot
    ) -> None:
        """The view has no idea what ``(RL)3`` means, and must not pretend to.

        Expanding here would put a flat string back in the box and throw away
        the shorthand -- the model owns the grammar (model/rule_macro.py), and a
        press is intent, never a change of its own.
        """
        window.set_rule_string("((rr)2l)2")
        with qtbot.waitSignal(window.rule_string_applied, timeout=500) as blocker:
            qtbot.mouseClick(window.apply_rule_button, Qt.MouseButton.LeftButton)
        assert blocker.args == ["((rr)2l)2"]
        assert window.rule_input.toPlainText() == "((rr)2l)2"

    def test_ant_type_combo_forwards_the_visitor_name(self, window: MainWindow, qtbot) -> None:
        window.set_ant_types(
            [("Normal", "NormalAntHeadVisitor"), ("U-turn", "UTurnAntHeadVisitor")]
        )
        with qtbot.waitSignal(window.ant_type_selected, timeout=500) as blocker:
            window.ant_type_combo.setCurrentIndex(1)
        assert blocker.args == ["UTurnAntHeadVisitor"]

    def test_add_ant_forwards_coordinates_and_facing(self, window: MainWindow, qtbot) -> None:
        window.set_facings([("Up", 0), ("Right", 1), ("Down", 2), ("Left", 3)], current=3)
        window.x_spin.setValue(7)
        window.y_spin.setValue(-3)
        with qtbot.waitSignal(window.place_ant_requested, timeout=500) as blocker:
            qtbot.mouseClick(window.add_ant_button, Qt.MouseButton.LeftButton)
        assert blocker.args == [7, -3, 3]

    def test_add_ant_is_silent_when_no_facing_is_selected(self, window: MainWindow, qtbot) -> None:
        window.facing_combo.clear()
        with qtbot.assertNotEmitted(window.place_ant_requested):
            qtbot.mouseClick(window.add_ant_button, Qt.MouseButton.LeftButton)

    def test_the_stats_dropdown_forwards_the_ant_id(self, window: MainWindow, qtbot) -> None:
        """Choosing an ant in the Stats panel is an intent, not a repaint."""
        window.set_ant_choices([("NormalAntHead #0", 0), ("NormalAntHead #3", 3)], current=0)
        with qtbot.waitSignal(window.ant_selected, timeout=500) as blocker:
            window.ant_select_combo.setCurrentIndex(1)
        assert blocker.args == [3]

    def test_the_stats_dropdown_is_silent_when_there_is_no_ant(
        self, window: MainWindow, qtbot
    ) -> None:
        """Clearing an empty roster must not emit a phantom ant id."""
        window.set_ant_choices([("NormalAntHead #0", 0)], current=0)
        with qtbot.assertNotEmitted(window.ant_selected):
            window.ant_select_combo.clear()

    def test_choosing_a_preset_emits_its_key(self, window: MainWindow, qtbot) -> None:
        with qtbot.waitSignal(window.preset_selected, timeout=500) as blocker:
            window.preset_combo.setCurrentIndex(2)
        assert blocker.args == [PRESETS[2].key]

    def test_zoom_buttons_emit_intents(self, window: MainWindow, qtbot) -> None:
        with qtbot.waitSignals([window.zoom_in_requested, window.zoom_out_requested], timeout=500):
            qtbot.mouseClick(window.zoom_in_button, Qt.MouseButton.LeftButton)
            qtbot.mouseClick(window.zoom_out_button, Qt.MouseButton.LeftButton)

    @pytest.mark.parametrize(
        "label,key",
        [
            ("state 1", ColorKey.state(1)),
            ("state 2", ColorKey.state(2)),
            ("state 0 (blank)", ColorKey.blank()),
            ("NormalAntHead #0", ColorKey.ant(0)),
        ],
    )
    def test_pressing_a_swatch_names_the_colour_slot_it_was(
        self, window: MainWindow, qtbot, label: str, key: ColorKey
    ) -> None:
        """The legend says which colour was pressed, not just that a swatch was.

        A signal without the key would leave the controller guessing which row was
        clicked by re-reading the panel it wrote, and the panel carries labels
        rather than keys. The key has to name the *kind* too: "state 0" and "the
        first ant head" are both zero, and getting that wrong recolours the canvas
        when the user meant an ant.
        """
        window.set_color_rows(_pickable_legend())
        window.show()
        qtbot.waitForWindowShown(window)

        with qtbot.waitSignal(window.color_requested, timeout=500) as blocker:
            qtbot.mouseClick(_swatch_for(window, label), Qt.MouseButton.LeftButton)
        assert blocker.args == [key]

    def test_a_header_row_has_no_swatch_to_press(self, window: MainWindow, qtbot) -> None:
        """Headers print no colour, so they get no swatch and nothing to pick.

        Every row that *does* show a colour is pressable now -- the canvas and the
        ant heads as much as the states -- so what is left to pin down is that a
        heading stays a heading: pressing one must not open a picker, because there
        is no colour there for the picker to seed itself with.
        """
        window.set_color_rows(_pickable_legend())
        window.show()
        qtbot.waitForWindowShown(window)

        for label in ("cells", "ant heads (1)"):
            row = _row_for(window, label)
            assert row.findChild(QFrame, "colorSwatch") is None, label

        with qtbot.assertNotEmitted(window.color_requested):
            qtbot.mouseClick(_row_for(window, "cells"), Qt.MouseButton.LeftButton)

    def test_reset_colors_button_emits(self, window: MainWindow, qtbot) -> None:
        window.set_colors_customized(True)
        with qtbot.waitSignal(window.reset_colors_requested, timeout=500):
            qtbot.mouseClick(window.reset_colors_button, Qt.MouseButton.LeftButton)

    def test_reset_colors_button_is_disabled_until_it_has_something_to_undo(
        self, window: MainWindow
    ) -> None:
        """A reset button that does nothing reads as a broken button."""
        assert not window.reset_colors_button.isEnabled()
        window.set_colors_customized(True)
        assert window.reset_colors_button.isEnabled()
        window.set_colors_customized(False)
        assert not window.reset_colors_button.isEnabled()


class TestHeatMapSwitch:
    """The box that says how the canvas is coloured -- and nothing else.

    A heat map is also the one colouring whose legend holds no picks: its colours come
    from the scale rather than from the user, so the panel stops offering ramp
    swatches at all. Both halves are worth pinning at the view, because both are
    shapes the view could get wrong on its own: a box that painted when clicked, and a
    derived colour dressed up as a pickable one.
    """

    def test_the_box_starts_unchecked(self, window: MainWindow) -> None:
        """State colouring is the default; the heat map is something you ask for."""
        assert window.heatmap_enabled() is False

    def test_clicking_the_box_reports_the_mode_it_was_clicked_into(
        self, window: MainWindow, qtbot
    ) -> None:
        """The signal carries the wanted mode, since the model owns the actual one."""
        window.show()
        qtbot.waitForWindowShown(window)

        with qtbot.waitSignal(window.heatmap_toggled, timeout=500) as blocker:
            _click_checkbox(window.heatmap_check, qtbot)
        assert blocker.args == [True]

        with qtbot.waitSignal(window.heatmap_toggled, timeout=500) as blocker:
            _click_checkbox(window.heatmap_check, qtbot)
        assert blocker.args == [False]

    def test_clicking_the_box_paints_nothing(self, window: MainWindow, qtbot) -> None:
        """The mode belongs to the model; the box may only ask for it."""
        _paint_sample_cells(window)
        before = _canvas_snapshot(window)
        window.show()
        qtbot.waitForWindowShown(window)

        _click_checkbox(window.heatmap_check, qtbot)

        assert _canvas_snapshot(window) == before

    def test_the_setter_follows_the_model_without_answering_for_it(
        self, window: MainWindow, qtbot
    ) -> None:
        """A sync is not a click.

        The model owns the mode so that it survives a Clear, so the box has to be
        able to follow it -- and a follow that announced itself as a click would
        hand the controller a change it had just made.
        """
        with qtbot.assertNotEmitted(window.heatmap_toggled):
            window.set_heatmap_enabled(True)
            window.set_heatmap_enabled(True)  # already there, so already silent
            window.set_heatmap_enabled(False)

        assert window.heatmap_enabled() is False

    def test_the_heat_legend_offers_no_ramp_row_to_pick(
        self, window: MainWindow, qtbot
    ) -> None:
        """A derived scale has nothing for an override to override.

        The heat legend is a header naming the span plus the canvas row -- no swatch
        rows, because the ramp is a continuum and one row can only stand for one
        colour. The header prints no colour, so it gets no swatch and no key, and
        pressing it has to be silent. The keyed row underneath it still opens the
        picker, which is what makes that silence a statement about the ramp rather
        than about the panel.
        """
        window.set_color_rows(_heat_ramp_legend())
        window.show()
        qtbot.waitForWindowShown(window)

        with qtbot.assertNotEmitted(window.color_requested):
            qtbot.mouseClick(
                _row_for(window, "cells (visits: 1-88, coldest to hottest)"),
                Qt.MouseButton.LeftButton,
            )

        with qtbot.waitSignal(window.color_requested, timeout=500):
            qtbot.mouseClick(_swatch_for(window, "state 0 (blank)"), Qt.MouseButton.LeftButton)


class TestHeatRangeField:
    """The ``range(x) = __`` row: a field that reports text and paints nothing.

    The row is the only place a user can say what a visit count *means*, so the two
    things worth pinning at the view are that it hands over the characters as typed --
    compiling and validating them is the model's job, and a view that tidied them would
    be a view disagreeing with its own field -- and that it arrives only with the heat
    map it belongs to. The third is the rule every widget in this panel obeys: pressing
    something may not draw something.
    """

    def test_the_field_starts_at_the_linear_range(self, window: MainWindow) -> None:
        """``x`` is the default the model starts with, so the panel says the same."""
        assert window.heat_range_expression() == "x"

    def test_the_row_reads_as_a_function_of_x(self, window: MainWindow) -> None:
        """The label is the sentence the field completes: ``range(x) = sqrt(x)``."""
        assert window.heat_range_row.findChild(QLabel).text() == "range(x) ="

    def test_the_row_appears_only_with_the_heat_map(self, window: MainWindow) -> None:
        """A scale for a ramp that is not being drawn is a field that can only confuse.

        ``isVisibleTo`` is the honest read here: the window itself is never shown for
        most of these tests, so ``isVisible`` is False whatever the panel does.
        """
        assert window.heat_range_visible() is False

        window.set_heat_range_visible(True)
        assert window.heat_range_visible() is True

        window.set_heat_range_visible(False)
        assert window.heat_range_visible() is False

    def test_pressing_enter_reports_the_text_exactly_as_typed(
        self, window: MainWindow, qtbot
    ) -> None:
        """No trimming, no rewriting, no opinion about what it should have been."""
        window.show()
        qtbot.waitForWindowShown(window)
        window.heat_range_edit.clear()
        qtbot.keyClicks(window.heat_range_edit, "log( x )")

        with qtbot.waitSignal(window.heat_range_applied, timeout=500) as blocker:
            qtbot.keyClick(window.heat_range_edit, Qt.Key.Key_Return)
        assert blocker.args == ["log( x )"]

    def test_tabbing_out_of_the_field_reports_it_too(self, window: MainWindow, qtbot) -> None:
        """Editing ends two ways, and neither may be the one that loses the change."""
        window.show()
        qtbot.waitForWindowShown(window)
        window.heat_range_edit.setFocus()
        window.heat_range_edit.clear()
        qtbot.keyClicks(window.heat_range_edit, "sqrt(x)")

        with qtbot.waitSignal(window.heat_range_applied, timeout=500) as blocker:
            qtbot.keyClick(window.heat_range_edit, Qt.Key.Key_Tab)
        assert blocker.args == ["sqrt(x)"]

    def test_editing_the_field_paints_nothing(self, window: MainWindow, qtbot) -> None:
        """The range belongs to the model; the field may only ask for it."""
        _paint_sample_cells(window)
        before = _canvas_snapshot(window)
        window.show()
        qtbot.waitForWindowShown(window)

        qtbot.keyClicks(window.heat_range_edit, "log(x)")
        qtbot.keyClick(window.heat_range_edit, Qt.Key.Key_Return)

        assert _canvas_snapshot(window) == before

    def test_the_setter_follows_the_model_without_answering_for_it(
        self, window: MainWindow, qtbot
    ) -> None:
        """A sync is not an edit.

        The field is written from two directions: typed into, and reported back by the
        controller after a range was installed. A follow that announced itself as an
        edit would hand the controller a change it had just made -- and on a rejected
        edit the panel has to be settable without the rejection firing again.
        """
        with qtbot.assertNotEmitted(window.heat_range_applied):
            window.set_heat_range_expression("pow(x, 0.25)")
            window.set_heat_range_expression("pow(x, 0.25)")  # already there, silent
            window.set_heat_range_expression("x")

        assert window.heat_range_expression() == "x"


class TestNoBusinessLogicInView:
    """The view must not mutate what it displays. Clicking a transport button
    must leave an already-painted canvas exactly as it was -- if a rule or a
    state transition leaked into the widget layer, pressing Play would itself
    advance or clear the world. The canvas here is pre-populated by hand, so
    there is no simulation for anything else to have changed it."""

    def test_pressing_the_toolbar_leaves_the_canvas_alone(self, window: MainWindow, qtbot) -> None:
        _paint_sample_cells(window)
        before = _canvas_snapshot(window)

        buttons = (
            window.play_button,
            window.step_button,
            window.reset_button,
            window.zoom_in_button,
            window.apply_rule_button,
        )
        for button in buttons:
            qtbot.mouseClick(button, Qt.MouseButton.LeftButton)

        assert _canvas_snapshot(window) == before

    def test_adding_an_ant_does_not_paint(self, window: MainWindow, qtbot) -> None:
        """Emitting the intent is all the view may do; the controller decides
        whether an ant is actually created and where it paints."""
        _paint_sample_cells(window)
        before = _canvas_snapshot(window)
        window.set_facings([("Up", 0)], current=0)
        qtbot.mouseClick(window.add_ant_button, Qt.MouseButton.LeftButton)
        assert _canvas_snapshot(window) == before

    def test_pressing_a_swatch_recolours_nothing_and_opens_nothing(
        self, window: MainWindow, qtbot
    ) -> None:
        """The colour path is the newest place a view could act on its own.

        Pressing a swatch has to leave the canvas exactly as it was *and* leave the
        picker hidden: opening it is the controller's call, because only the
        controller knows the colour the picker should be seeded from. Checked for
        every kind of row, since the canvas and the ant markers are now pickable
        too -- and the canvas row is the one where a view acting on its own would
        be hardest to see, because recolouring the background leaves no cell behind
        to diff against.
        """
        _paint_sample_cells(window)
        window.set_color_rows(_pickable_legend())
        window.show()
        qtbot.waitForWindowShown(window)
        canvas = window.grid_view.background_color()
        before = _canvas_snapshot(window)

        for label in ("state 1", "state 0 (blank)", "NormalAntHead #0"):
            qtbot.mouseClick(_swatch_for(window, label), Qt.MouseButton.LeftButton)

        assert _canvas_snapshot(window) == before
        assert window.grid_view.background_color() == canvas
        assert not window.color_picker.is_picking
        assert window.color_picker.key is None

    def test_view_imports_neither_model_nor_controller(self) -> None:
        """Dependency direction is the point of the whole layout.

        Checked against the import statements rather than the rendered module,
        so a docstring that mentions `model` (several do) does not trip it and a
        real import inside a function does not slip past.
        """
        import ast
        import importlib

        for name in ("view.main_window", "view.grid_view", "view.color_picker"):
            module = importlib.import_module(name)
            tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
            imported: list[str] = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imported.extend(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and not node.level:
                    imported.append(node.module or "")
            offenders = [n for n in imported if n.split(".")[0] in {"model", "controller"}]
            assert not offenders, f"{name} must not import the model: {offenders}"


class TestNoPanelTooltips:
    """The panels ask for no tooltips; the two floating controls still do.

    A tooltip is a frameless top-level window of Qt's own, and it re-arms its
    hover timer whenever a widget appears under a cursor that has not moved. The
    Colors legend and the Stats rows are deleted and rebuilt whenever a ruleset
    gains a state, an ant is placed, or the heat ramp's scale shifts -- so the
    panels answered a still mouse with a stack of windows that vanished before
    anyone could read them. The zoom overlay and the colour picker are built once
    and nothing rebuilds them, so their one-off hints stay.

    Both halves are pinned on purpose: the easy way to make this test pass is to
    silence the whole window, which is the wrong fix.
    """

    def test_no_panel_widget_asks_for_a_tooltip(self, window: MainWindow) -> None:
        guards = (window.zoom_overlay, window.color_picker)

        def _under_a_guard(widget: QWidget) -> bool:
            return any(widget is guard or guard.isAncestorOf(widget) for guard in guards)

        offenders = [
            f"{type(widget).__name__}#{widget.objectName()} -> {widget.toolTip()!r}"
            for widget in window.findChildren(QWidget)
            if widget.toolTip() and not _under_a_guard(widget)
        ]
        assert offenders == []

    def test_rebuilt_rows_stay_quiet(self, window: MainWindow) -> None:
        """The rebuild paths are what used to pop, so scan after running them.

        The rows a simulation replaces are the ones built on demand by the
        setters -- the legend rows and the two Stats lists -- so an assertion on
        the freshly-constructed window alone would miss a tooltip that only the
        rebuild put back.
        """
        window.set_color_rows(_long_legend())
        window.set_world_stats(_long_world_rows())
        window.set_ant_stats(_ant_rows())

        labels = window.findChildren(QLabel)
        assert labels, "the panels should have rows left to check"
        assert [label for label in labels if label.toolTip()] == []

    def test_the_floating_controls_keep_their_tooltips(self, window: MainWindow) -> None:
        """Neither is ever rebuilt, so neither ever stacked a pop-up."""
        assert window.zoom_overlay.zoom_in_button.toolTip() == "Zoom in"
        assert window.zoom_overlay.zoom_out_button.toolTip() == "Zoom out"
        assert window.color_picker.done_button.toolTip()
        assert window.color_picker.cancel_button.toolTip()


def _click_checkbox(checkbox: QWidget, qtbot) -> None:
    """Press a checkbox on its indicator, not on its label.

    ``QCheckBox.hitButton`` only accepts a press inside the little square, so
    clicking a wide checkbox at its centre lands on the text and toggles nothing --
    which is how a first pass at the heat-map press test came out silent. The
    window has to be shown first: an unshown child has no laid-out geometry, and
    then even the indicator is not where the click is aimed.
    """
    qtbot.mouseClick(
        checkbox,
        Qt.MouseButton.LeftButton,
        pos=QPoint(2, max(checkbox.height() // 2, 1)),
    )


def _paint_sample_cells(window: MainWindow) -> None:
    """Draw a few cells directly into the canvas, with no simulation involved.

    Without this the "nothing was painted" assertions would be vacuous: an empty
    canvas stays empty no matter what the view does, so asserting on it proves
    nothing.
    """
    window.grid_view.set_cell(0, 0, 1, "#ff0000")
    window.grid_view.set_cell(1, 2, 1, "#ff0000")
    window.grid_view.set_cell(-3, -3, 2, "#00ff00")


def _canvas_snapshot(window: MainWindow) -> dict:
    """cell -> colour for everything currently drawn. Deliberately ignores the
    zoom transform, which the view is allowed to change."""
    grid = window.grid_view
    return {key: item.brush().color().name() for key, item in grid._items.items()}


def _world_rows() -> list[tuple[str, str]]:
    """A realistically wide World section: five-digit numbers, long labels."""
    return [
        ("Steps", "4,320"),
        ("Visited cells", "1,024"),
        ("Painted cells", "96"),
        ("Total moves", "8,640"),
        ("L moves", "2,110"),
        ("R moves", "1,983"),
        ("cells in state 0", "928"),
        ("cells in state 1", "96"),
    ]


def _long_world_rows(states: int = 12) -> list[tuple[str, str]]:
    """The World section a 12-state ruleset writes: tallies plus a state ramp."""
    rows = _world_rows()[:4]
    rows += [("L moves", "2,110"), ("R moves", "1,983"), ("S moves", "12"), ("U moves", "0")]
    rows += [(f"cells in state {index}", str(index * 7)) for index in range(states)]
    return rows


def _ant_rows() -> list[tuple[str, str]]:
    """A realistically wide Ant section: negative coordinates and big counts."""
    return [
        ("Position", "-118, 55"),
        ("Facing", "down"),
        ("Placed at", "0, 0"),
        ("Moves", "4,320"),
        ("L moves", "2,110"),
        ("R moves", "1,983"),
    ]


def _stat_rows(container: QWidget) -> list[tuple[str, str]]:
    """(label, value) pairs out of a Stats section's grid, in display order.

    Read back through the layout rather than through the view's row helper: what
    the panel *shows* is the contract, and how it holds the rows is not.
    """
    grid = container.layout()
    rows: dict[int, list[str]] = {}
    for index in range(grid.count()):
        widget = grid.itemAt(index).widget()
        if widget is None:
            continue
        row, column, _, _ = grid.getItemPosition(index)
        rows.setdefault(row, ["", ""])[column] = widget.text()
    return [(values[0], values[1]) for _, values in sorted(rows.items())]


def _stat_name_labels(container: QWidget) -> dict[str, QLabel]:
    """The name label of every row the grid is *showing*, keyed by its text.

    Through the layout rather than the child list, which is the whole point: a
    row that leaves the panel is hidden and kept for reuse, so the child list
    also holds rows nobody is being shown, and a helper that read it would let a
    stale row hide inside a test about what is on screen.
    """
    grid = container.layout()
    found: dict[str, QLabel] = {}
    for index in range(grid.count()):
        widget = grid.itemAt(index).widget()
        if widget is not None and widget.objectName() == "statName":
            found[widget.text()] = widget
    return found


def _color_rows(window: MainWindow) -> list[QWidget]:
    """Every legend row currently parented to the Colors panel, leaked or not.

    Deliberately the parent's child list rather than the layout's slots. The bug
    being guarded against is rows that are gone from the layout but still live
    widgets, and asking the layout for them is exactly the question that gets
    answered "nothing is wrong".
    """
    return [child for child in window.color_rows.children() if isinstance(child, QWidget)]


def _color_row_labels(window: MainWindow) -> list[str]:
    return [row.findChild(QLabel).text() for row in _color_rows(window)]


def _heat_ramp_legend() -> list[tuple[str, str, ColorKey | None]]:
    """The legend shape heat-map mode sends: the scale named, not sampled.

    The same panel answering a different question -- the header names the visit span
    the ramp runs over, and there are no ramp swatches under it, because the colours
    come from a continuum rather than from a set the panel could list or the user
    could pick. The blank and ant rows keep their keys: a heat map recolours cells,
    not the canvas or the markers.
    """
    return [
        ("cells (visits: 1-88, coldest to hottest)", "", None),
        ("state 0 (blank)", "#ffffff", ColorKey.blank()),
        ("ant heads (1)", "", None),
        ("NormalAntHead #0", "#c0392b", ColorKey.ant(0)),
    ]


def _pickable_legend() -> list[tuple[str, str, ColorKey | None]]:
    """A small legend with every kind of row in it, in panel order.

    Two state rows, a header, the blank row and an ant row: the shape the
    controller actually sends, so the press tests below answer the question the
    real legend poses rather than a simplified one. Every coloured row is
    pickable; only the header is not.
    """
    return [
        ("cells", "", None),
        ("state 1", "#ff0000", ColorKey.state(1)),
        ("state 2", "#00ff00", ColorKey.state(2)),
        ("state 0 (blank)", "#ffffff", ColorKey.blank()),
        ("ant heads (1)", "", None),
        ("NormalAntHead #0", "#c0392b", ColorKey.ant(0)),
    ]


def _swatch_for(window: MainWindow, label: str) -> QFrame:
    """The swatch in the row labelled *label*, or a test failure if there is none."""
    row = _row_for(window, label)
    swatch = row.findChild(QFrame, "colorSwatch")
    assert swatch is not None, f"row {label!r} has no swatch to press"
    return swatch


def _row_for(window: MainWindow, label: str) -> QWidget:
    """The row widget labelled *label*, swatch or not."""
    for row in _color_rows(window):
        text = row.findChild(QLabel)
        if text is not None and text.text() == label:
            return row
    raise AssertionError(f"no legend row labelled {label!r}")


def _long_legend(rows: int = 10) -> list[tuple[str, str, ColorKey | None]]:
    """A deliberately long legend: two section headers plus a wall of states.

    Every coloured row carries a pick key -- states, the blank canvas, the ant
    head -- and only the two headers are inert. This helper is where a legend long
    enough to scroll gets built, so it has to stay a faithful picture of what the
    controller sends.
    """
    entries: list[tuple[str, str, ColorKey | None]] = [("cells", "", None)]
    entries += [
        (f"state {index}", "#000000", ColorKey.state(index)) for index in range(1, rows)
    ]
    entries += [
        ("state 0 (blank)", "#ffffff", ColorKey.blank()),
        ("ant heads", "", None),
        ("NormalAntHead #0", "#ff0000", ColorKey.ant(0)),
    ]
    return entries
