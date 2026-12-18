"""The main window: every panel from the mock-up, minus any logic.

Layout mirrors the wireframe::

    +---------------------------------------------------------------+
    | Presets [____v]      [stop][pause][play][step]   Steps: [ 1 ] |
    +------------+-----------------------------+--------------------+
    | AntType    |                             | Rules              |
    | [______v]  |                             | [editable string]  |
    +------------+        GRID VIEW             | [apply]            |
    | Ant Placer |        (the canvas)         | grammar hint       |
    | x [_] add  |                             +--------------------+
    | y [_]      |                             | colors:            |
    | facing [v] +-----------------------------+ state 1 [swatch]   |
    | Stats      |  [^ 100% v] floats over     | state 2 [swatch]   |
    | ant [___v] |  the canvas's corner        | ...                |
    | world rows |                             |                    |
    | ant rows   |                             |                    |
    +------------+-----------------------------+--------------------+

Signals are named after user *intent*, never after Qt widgets, so the
controller can be re-pointed at a different widget without edits.

Two things changed when the Visitor engine replaced the GUI's own model:

* **AntType picks a visitor, not a rule table.** There is one World with one
  ruleset, so the ant type is a whole-simulation setting. Choosing it routes to
  `LangtonAntModel.set_visitor_type`, which converts the existing ants in place
  rather than dropping them.
* **The Rules box is editable.** Each ant type declares a grammar (`NormalAnt`
  needs exactly two symbols, `S` is invalid for a ColorAnt, ...), and a
  character-level `QValidator` cannot express that. So the box takes free text
  and the controller commits it, catching `RuleError` to explain the rejection.
  See `model/README.md`, "Validation on commit".

The Stats panel is an ant dropdown over two vertical label/value lists: the
world's numbers first, then the selected ant's. It used to be a four-column
table, and a four-column table inside a 220-pixel column truncates its headers
*and* its cells -- most of what could be read was three letters, and horizontal
scrolling did not help because all four columns were already stretched to the
panel's width. One label and one value per line fits the column's width with no
sideways scrolling at all; how many rows there are is the ruleset's decision, so
the list scrolls vertically in a genuinely short window instead of squashing its
rows, and the dropdown is what lets the panel go deep on a single ant rather
than squeezing every ant into one cramped row.

**Nothing in the toolbar or the three panels carries a tooltip.** Qt renders a
tooltip as its own frameless top-level window and re-arms its hover timer
whenever the widget under the cursor is replaced -- and the Colors legend and the
Stats rows are replaced constantly: every state a ruleset gains, every ant
placed, and every shift of the heat ramp's scale rebuilds them under a watching
mouse. What that bought was a stack of windows too quick to read, which is worse
than no tooltip at all. The two widgets that are *stable* under the cursor keep
theirs -- the zoom overlay and the colour picker are built once and nothing
rebuilds them mid-run -- and ``test_main_window.py`` pins both halves of that
line so a future edit cannot quietly put the pop-ups back.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from utility.color_keys import ColorKey
from view.color_picker import ColorPicker
from view.grid_view import GridView
from view.zoom_overlay import ZoomOverlay

#: The fewest legend rows the Colors panel keeps visible when the column runs out
#: of room. The panel takes whatever vertical space the column has left over (see
#: _build_right_column), so this is a floor, not a ceiling: it is what stops a
#: 24-row legend in a short window from being squeezed down to a sliver while the
#: Rules panel above it keeps its full height.
_MIN_VISIBLE_COLOR_ROWS = 4

#: The fewest Stats rows the panel keeps visible when the column runs out of
#: room. Row count is decided by the ruleset (one `cells in state n` row per
#: state reached) and by nothing else in the window, so the list has a floor
#: rather than a ceiling: below it the panel scrolls, and the window stays
#: shrinkable.
_MIN_VISIBLE_STAT_ROWS = 6


class _StatRows:
    """One label and one value per line, stacked in a QGridLayout.

    Two decisions here are doing the work:

    * The pair goes into a grid -- label in column 0, value in column 1 -- so
      the values line up down the panel. The Stats panel used to be a four-column
      table inside a narrow column, and every header and cell came out truncated;
      a label/value grid keeps each label whole at the panel's own width.
    * Widgets are keyed by label and **never destroyed**. The controller
      refreshes the stats on *every* tick, and the label set itself flickers
      during a run -- the `cells in state n` rows exist only for states some
      cell currently holds -- so a panel that destroyed and rebuilt fifteen
      QLabels on each flicker would spend more time creating widgets than
      showing numbers, and every teardown would unparent a widget that is on
      screen. A row that leaves is therefore taken out of the layout and
      *hidden*, and kept: the next tick may ask for it back, and the pool is
      bounded by the labels a run can name -- the ruleset's states, its rule
      symbols, and a fixed handful.

    Labels must therefore be unique within a section, which they are: they come
    from unique rule symbols and state indices.
    """

    def __init__(self, grid: QGridLayout) -> None:
        self._grid = grid
        #: The widget the grid sits on. Every row is created as its child, so a
        #: row is never a parentless -- which in Qt means top-level -- widget,
        #: not even for the moment between being built and being laid out.
        self._host = grid.parentWidget()
        self._rows: dict[str, tuple[QLabel, QLabel]] = {}
        #: label -> row minimum height, measured when the row is built.
        self._heights: dict[str, int] = {}
        self._labels: list[str] = []

    def set_rows(self, rows: list[tuple[str, str]]) -> None:
        """Show *(label, value)* pairs, top to bottom, reusing what fits."""
        names = [label for label, _ in rows]
        if names != self._labels:
            self._sync(names)
        for label, value in rows:
            self._rows[label][1].setText(value)

    def _sync(self, names: list[str]) -> None:
        """Lay out *names*, hiding the rows that no longer belong.

        Rows are added, re-positioned and hidden here; none is destroyed. The
        label set is *not* stable during a run: the `cells in state n` rows exist
        only for states some cell currently holds, and a ruleset with a stay rule
        (`N`) empties and refills them on nearly every tick. Tearing those rows
        down and rebuilding them cost more per tick than the step they reported
        -- measured 1.7 ms per tick against 0.04 ms for a ruleset whose rows do
        not flicker, which is why an `N` ruleset ran at a quarter of the tick
        rate of an L/R one -- and the teardown was worse than merely slow:
        `setParent(None)` on a row that is on screen is the one Qt operation
        documented to hide a widget and show it again, and a parentless widget
        *is* a window, so a panel whose rows flicker was handing the window
        system a top-level surface per departing row, sixty times a second.
        Hidden and kept costs two flags instead, and the pool stays bounded by
        what a run can name: its states, its rule symbols, and a fixed handful.
        """
        wanted = set(names)

        for label in [held for held in self._rows if held not in wanted]:
            # Out of the layout first: a widget that leaves the grid keeps its
            # last geometry and would go on painting where it was. Then hidden,
            # so a row the panel no longer describes is off the screen as well
            # as off the grid -- and it stays a child, so the tick that asks for
            # it back shows the same widgets rather than building new ones.
            for widget in self._rows[label]:
                self._grid.removeWidget(widget)
                widget.setVisible(False)

        # Every visible row goes back through the layout, because rows join and
        # leave in the middle -- "cells in state 2" appears while "cells in
        # state 1" is still on screen -- and a QGridLayout's positions are
        # explicit. The widgets survive; only their grid row moves. The minimum
        # heights are cleared across the whole previous span first, or a row that
        # leaves leaves a strip of empty height behind it.
        for index in range(len(self._labels)):
            self._grid.setRowMinimumHeight(index, 0)
        for index, label in enumerate(names):
            if label not in self._rows:
                self._rows[label] = self._build_row(label)
            for column, widget in enumerate(self._rows[label]):
                self._grid.removeWidget(widget)
                self._grid.addWidget(widget, index, column)
                widget.setVisible(True)
            self._grid.setRowMinimumHeight(index, self._heights[label])
        self._labels = list(names)

    def _build_row(self, label: str) -> tuple[QLabel, QLabel]:
        """One label/value pair, plus the height its row has to keep.

        Parented at creation rather than adopted by the layout: a widget with no
        parent *is* a window in Qt, so a row born parentless spends its first
        moments as a top-level surface waiting only for someone to show it.
        """
        name_label = QLabel(label, self._host)
        name_label.setObjectName("statName")
        value_label = QLabel(self._host)
        value_label.setObjectName("statValue")
        # Selectable so a number can be copied out of the panel.
        value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        # A QLabel's *minimum* height is a fraction of the text it holds, so a
        # tight column resolves the squeeze by clipping the text -- the exact
        # failure this panel exists to fix. Pinning the row minimum to the
        # label's own height means a tight column scrolls instead, which is how
        # the Colors legend already behaves. Measured once, when the row is
        # built: every row is a QLabel in the same font, so re-querying the font
        # metrics per row per tick is exactly the cost the reuse above avoids.
        self._heights[label] = max(
            name_label.sizeHint().height(), value_label.sizeHint().height()
        )
        return name_label, value_label


class _ColorSwatch(QFrame):
    """A legend swatch that reports being pressed, and does nothing else.

    ``QFrame`` has no pressed signal, so either the window filters mouse events on
    every swatch (and has to keep a widget -> colour-slot map alive across legend
    rebuilds, which is exactly the stale-reference bug the rebuild tests guard
    against) or the key rides on the widget itself. It rides on the widget: a row
    that is deleted takes its key with it, and a press can only ever name a row
    that exists.
    """

    pressed = pyqtSignal(object)

    def __init__(self, key: ColorKey, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._key = key

    @property
    def key(self) -> ColorKey:
        return self._key

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if event.button() == Qt.MouseButton.LeftButton:
            self.pressed.emit(self._key)
            event.accept()
            return
        super().mousePressEvent(event)


class MainWindow(QWidget):
    """Top-level window. Talks to the world only through signals + setters."""

    # -- intent signals ------------------------------------------------------
    preset_selected = pyqtSignal(str)
    ant_type_selected = pyqtSignal(str)
    rule_string_applied = pyqtSignal(str)
    start_requested = pyqtSignal()
    pause_requested = pyqtSignal()
    stop_requested = pyqtSignal()
    step_requested = pyqtSignal()
    steps_per_tick_changed = pyqtSignal(int)
    place_ant_requested = pyqtSignal(int, int, int)
    reset_requested = pyqtSignal()
    #: The stats panel asking which ant head to describe. Carries the ant id.
    ant_selected = pyqtSignal(int)
    zoom_in_requested = pyqtSignal()
    zoom_out_requested = pyqtSignal()
    #: A legend swatch was pressed, so its colour should be picked. Carries the
    #: ColorKey for that row -- a state, the canvas, or an ant head -- because the
    #: three kinds cannot share one key space. The view does nothing with its own
    #: press, and it does not decide which rows are pickable either: the
    #: controller hands a key to the rows that have a colour to change.
    color_requested = pyqtSignal(object)
    #: The colour chosen for a swatch, forwarded from the floating picker.
    color_committed = pyqtSignal(object, str)
    #: Back to the derived colours -- the one affordance the "overrides survive
    #: everything" decision costs.
    reset_colors_requested = pyqtSignal()
    #: Colour the canvas by how many times each cell has been visited instead of
    #: by the state it holds. Carries the wanted mode, because the box knows only
    #: that it was clicked: what the mode *is* belongs to the model, and a view
    #: that guessed it would be a view that could paint.
    heatmap_toggled = pyqtSignal(bool)
    #: The heat map's range function, typed into ``range(x) = __``. Carried as the
    #: text exactly as it was written: compiling it and deciding what is legal is the
    #: model's job, and a view that tidied the text would be a view disagreeing with
    #: its own field.
    heat_range_applied = pyqtSignal(str)

    def __init__(self, preset_names: list[tuple[str, str]], parent=None) -> None:
        super().__init__(parent)
        self.preset_names = preset_names
        self.setWindowTitle("Ant Lab - PyQt6 MVC")
        self.resize(1100, 720)
        #: ColorKey -> that row's swatch, so the picker can be parked beside the
        #: row it belongs to. Rebuilt with the legend, which is what keeps it from
        #: naming a row that has already been deleted.
        self._swatches: dict[ColorKey, _ColorSwatch] = {}
        self._build_ui()
        self._wire_ui()
        # Apply the rest state now, not only when the controller refreshes, so a
        # bare MainWindow never offers Pause/Stop as if something were running.
        self.set_running(False)

    # ------------------------------------------------------------------ build
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.addWidget(self._build_toolbar())
        root.addWidget(self._build_body(), 1)
        # Built after the body: the overlay is a child of the canvas, so GridView
        # has to exist before it can host one.
        self._build_zoom_overlay()
        # Also after the body: the picker is parked beside a legend swatch, and
        # it is built once and hidden between picks rather than per pick.
        self._build_color_picker()
        self.status_label = QLabel("Ready")
        self.status_label.setObjectName("statusLabel")
        # A QLabel's minimumSizeHint is the width of its whole text, and a box
        # layout treats that as a floor for the window. Preset notes are prose --
        # Langton's is ~470 characters -- so an unwrapped status label demanded
        # a ~4400px-wide window that could not be shrunk. `Ignored` horizontal
        # policy means "take whatever width the layout gives you", and wrapping
        # with heightForWidth lets the label trade width for the lines it needs.
        self.status_label.setWordWrap(True)
        status_policy = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        status_policy.setHeightForWidth(True)
        self.status_label.setSizePolicy(status_policy)
        root.addWidget(self.status_label)

    def _build_toolbar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("toolbar")
        layout = QHBoxLayout(bar)

        layout.addWidget(QLabel("Presets"))
        self.preset_combo = QComboBox()
        self.preset_combo.setObjectName("presetCombo")
        for key, label in self.preset_names:
            self.preset_combo.addItem(label, key)
        layout.addWidget(self.preset_combo)

        layout.addStretch(1)

        self.stop_button = QPushButton("Stop")
        self.stop_button.setObjectName("stopButton")
        self.pause_button = QPushButton("Pause")
        self.pause_button.setObjectName("pauseButton")
        self.play_button = QPushButton("Play")
        self.play_button.setObjectName("playButton")
        self.step_button = QPushButton("Step")
        self.step_button.setObjectName("stepButton")
        for button in (self.stop_button, self.pause_button, self.play_button, self.step_button):
            button.setMinimumWidth(52)
            layout.addWidget(button)

        layout.addStretch(1)

        # The mock-up's "Steps: 1" box is the batch size (how many ticks to run
        # per timer firing), NOT the step counter. The counter gets its own
        # label so the two numbers are never confused.
        self.step_count_label = QLabel("t=0")
        self.step_count_label.setObjectName("stepCount")
        layout.addWidget(self.step_count_label)

        layout.addWidget(QLabel("Steps:"))
        self.steps_spin = QSpinBox()
        self.steps_spin.setObjectName("stepsSpin")
        self.steps_spin.setRange(1, 100_000)
        self.steps_spin.setValue(1)
        self.steps_spin.setSuffix(" / tick")
        layout.addWidget(self.steps_spin)

        self.reset_button = QPushButton("Clear")
        self.reset_button.setObjectName("resetButton")
        layout.addWidget(self.reset_button)
        return bar

    def _build_body(self) -> QWidget:
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setObjectName("bodySplitter")
        splitter.addWidget(self._build_left_column())
        splitter.addWidget(self._build_canvas())
        splitter.addWidget(self._build_right_column())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 0)
        # The left column carries the Stats panel's label/value rows, so it is a
        # little wider than the wireframe's: the longest label ("Visited cells")
        # has to fit beside its number without either of them being clipped.
        splitter.setSizes([250, 610, 240])
        return splitter

    def _build_left_column(self) -> QWidget:
        column = QWidget()
        layout = QVBoxLayout(column)

        ant_type = QGroupBox("Ant Placer")
        ant_type.setObjectName("antPlacerGroup")
        form = QGridLayout(ant_type)

        self.ant_type_combo = QComboBox()
        self.ant_type_combo.setObjectName("antTypeCombo")
        form.addWidget(QLabel("AntType"), 0, 0, 1, 2)
        form.addWidget(self.ant_type_combo, 1, 0, 1, 2)

        self.x_spin = QSpinBox()
        self.x_spin.setObjectName("xSpin")
        self.y_spin = QSpinBox()
        self.y_spin.setObjectName("ySpin")
        for spin in (self.x_spin, self.y_spin):
            spin.setRange(-100_000, 100_000)
        form.addWidget(QLabel("X"), 2, 0)
        form.addWidget(self.x_spin, 2, 1)
        form.addWidget(QLabel("Y"), 3, 0)
        form.addWidget(self.y_spin, 3, 1)

        # Facing is a real input, not decoration: the 4-fold symmetric preset
        # only works because its four ants face four different ways.
        self.facing_combo = QComboBox()
        self.facing_combo.setObjectName("facingCombo")
        form.addWidget(QLabel("Facing"), 4, 0)
        form.addWidget(self.facing_combo, 4, 1)

        self.add_ant_button = QPushButton("add")
        self.add_ant_button.setObjectName("addAntButton")
        form.addWidget(self.add_ant_button, 2, 2, 3, 1)
        form.setColumnStretch(1, 1)
        layout.addWidget(ant_type)

        stats = QGroupBox("Stats")
        stats.setObjectName("statsGroup")
        stats_layout = QVBoxLayout(stats)

        # The panel's shape, top to bottom: a dropdown naming one ant, the
        # world's rows, then that ant's rows.
        #
        # All of it lives in one body widget inside a scroll area, for the reason
        # the Colors legend already documents. The row count is not the view's
        # choice -- a 9-state ruleset is nine `cells in state n` rows on top of
        # the tallies -- and a grid laid out inline pushes its full height into
        # the column's minimum, which is how a window ends up impossible to
        # shrink. Inside a scroll area the rows keep the height they ask for, the
        # panel scrolls when the window is genuinely short, and the minimum stays
        # a floor (_MIN_VISIBLE_STAT_ROWS) rather than the whole list.
        body = QWidget()
        body.setObjectName("statsBody")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(4)

        # Which ant the panel describes. Item data is the ant id rather than the
        # display name, because the id is what the controller keys every tally
        # by; two ants could in principle carry the same label.
        chooser = QHBoxLayout()
        chooser.addWidget(QLabel("Ant"))
        self.ant_select_combo = QComboBox()
        self.ant_select_combo.setObjectName("antSelectCombo")
        chooser.addWidget(self.ant_select_combo, 1)
        body_layout.addLayout(chooser)

        body_layout.addWidget(self._section_header("World"))
        self.world_stats = QWidget()
        self.world_stats.setObjectName("worldStats")
        self._world_rows = _StatRows(self._build_stat_grid(self.world_stats))
        body_layout.addWidget(self.world_stats)

        body_layout.addWidget(self._section_header("Selected ant"))
        self.ant_stats = QWidget()
        self.ant_stats.setObjectName("antStats")
        self._ant_rows = _StatRows(self._build_stat_grid(self.ant_stats))
        body_layout.addWidget(self.ant_stats)

        # Trailing spacer, so the body's leftover height gathers under the
        # numbers instead of being shared out between the rows: stretched
        # label/value pairs read as a table whose columns are drifting apart.
        body_layout.addStretch(1)

        self.stats_scroll = QScrollArea()
        self.stats_scroll.setObjectName("statsScroll")
        self.stats_scroll.setWidget(body)
        self.stats_scroll.setWidgetResizable(True)
        self.stats_scroll.setFrameShape(QFrame.Shape.NoFrame)
        # Horizontal scrolling is off on purpose. Every row is one short label and
        # one number wide, and a sideways scrollbar is the exact reading
        # experience this panel replaced -- so the body always spans the viewport
        # and the labels get whatever width the column has.
        self.stats_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.stats_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.stats_scroll.setMinimumHeight(_MIN_VISIBLE_STAT_ROWS * self.fontMetrics().height())
        stats_layout.addWidget(self.stats_scroll, 1)

        layout.addWidget(stats, 1)
        return column

    @staticmethod
    def _section_header(text: str) -> QLabel:
        """A bold divider naming one half of the Stats panel."""
        header = QLabel(text)
        header.setObjectName("statsHeader")
        font = header.font()
        font.setBold(True)
        header.setFont(font)
        return header

    @staticmethod
    def _build_stat_grid(container: QWidget) -> QGridLayout:
        """An empty label/value grid inside *container*, ready for _StatRows.

        Column 0 takes the stretch and column 1 only ever holds a number, so the
        labels get every pixel they ask for and the values still line up in a
        column down the panel. That alignment is the reason this is a grid and
        not a stack of label-then-value rows: read top-to-bottom, a column of
        numbers is a list you can scan.
        """
        grid = QGridLayout(container)
        grid.setContentsMargins(0, 0, 0, 0)
        # Tight rows, wide gutter: the list is meant to be scanned straight down,
        # so the vertical gap only needs to keep two lines of text from touching,
        # while the label and its number want clearing each other up.
        grid.setVerticalSpacing(2)
        grid.setHorizontalSpacing(10)
        grid.setColumnStretch(0, 1)
        grid.setColumnMinimumWidth(1, 48)
        return grid

    def _build_canvas(self) -> QWidget:
        frame = QFrame()
        frame.setObjectName("canvasFrame")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(0, 0, 0, 0)
        self.grid_view = GridView()
        layout.addWidget(self.grid_view)
        return frame

    def _build_right_column(self) -> QWidget:
        column = QWidget()
        layout = QVBoxLayout(column)

        rules = QGroupBox("Rules")
        rules.setObjectName("rulesGroup")
        rules_layout = QVBoxLayout(rules)

        self.rule_input = QPlainTextEdit()
        self.rule_input.setObjectName("ruleInput")
        self.rule_input.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.rule_input.setFixedHeight(64)
        rules_layout.addWidget(self.rule_input)

        self.apply_rule_button = QPushButton("apply")
        self.apply_rule_button.setObjectName("applyRuleButton")
        rules_layout.addWidget(self.apply_rule_button)

        # What this ant type will accept, spelled out. The controller renders
        # this from the GRAMMARS table in model/rules.py, so the hint cannot
        # drift away from the parser that rejects the input.
        self.grammar_label = QLabel("")
        self.grammar_label.setObjectName("grammarHint")
        self.grammar_label.setWordWrap(True)
        rules_layout.addWidget(self.grammar_label)

        self.rules_text = QPlainTextEdit()
        self.rules_text.setObjectName("rulesText")
        self.rules_text.setReadOnly(True)
        self.rules_text.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        rules_layout.addWidget(self.rules_text, 1)
        layout.addWidget(rules)

        colors = QGroupBox("Colors")
        colors.setObjectName("colorsGroup")
        colors_layout = QVBoxLayout(colors)

        # The heat-map switch sits at the top of the Colors panel rather than in
        # the toolbar or beside the canvas, because it is not an action: it is a
        # statement about what the colours on screen mean. The legend under it
        # changes with it -- state swatches give way to the visit-count ramp -- so
        # the control and the thing it re-labels belong in the one panel, and a
        # user who cannot tell which ramp they are looking at has been shown a
        # pattern they cannot read.
        self.heatmap_check = QCheckBox("heat map (colour by visits)")
        self.heatmap_check.setObjectName("heatmapCheck")
        colors_layout.addWidget(self.heatmap_check)

        # ``range(x) = __``, the one control for how far apart visit counts are on
        # the ramp. It belongs under the checkbox rather than in the Rules panel
        # because it says nothing about the simulation: the pattern's traffic and the
        # colours that reveal it are the same subject the panel above is about. It is
        # hidden until the heat map is on, since a scale for a ramp that is not being
        # drawn is a field that can only confuse -- and it starts at ``x``, the linear
        # ramp, so the panel agrees with the model whoever never touched it.
        #
        # The allowed functions are named here in the panel rather than left to a
        # tooltip: the legend rebuilds under a still cursor, and a tooltip is a
        # window of Qt's own (see TestNoPanelTooltips). The full list also arrives in
        # the status line the moment an unknown name is typed.
        self.heat_range_row = QWidget()
        self.heat_range_row.setObjectName("heatRangeRow")
        heat_range_layout = QHBoxLayout(self.heat_range_row)
        heat_range_layout.setContentsMargins(0, 0, 0, 0)
        heat_range_layout.addWidget(QLabel("range(x) ="))
        self.heat_range_edit = QLineEdit("x")
        self.heat_range_edit.setObjectName("heatRangeEdit")
        self.heat_range_edit.setPlaceholderText("x")
        heat_range_layout.addWidget(self.heat_range_edit, 1)
        heat_range_layout.addWidget(QLabel("sqrt, pow, log, x^2"))
        self.heat_range_row.setVisible(False)
        colors_layout.addWidget(self.heat_range_row)

        self.color_rows = QWidget()
        self.color_rows.setObjectName("colorRows")
        # Built with the widget instead of lazily in set_color_rows: _build_ui
        # always runs in __init__, so a setter can never arrive before this
        # exists, and there is no getattr(self, ...) dance to test around.
        self._color_layout = QVBoxLayout(self.color_rows)
        self._color_layout.setContentsMargins(0, 0, 0, 0)

        # The legend is inside a scroll area because its length is not the
        # view's choice: the ruleset decides how many state rows there are and
        # the user decides how many ants to place, so LRRRRRLLR plus a handful of
        # ants is easily a dozen rows. Laid out inline, those rows compete for
        # the column's height, and QBoxLayout resolves that competition by
        # shrinking rows below their content height -- which is how "state 1"
        # ended up printed on top of "state 2". Inside a scroll area the rows
        # always get the height they ask for; when they do not fit, the panel
        # scrolls instead of collapsing. set_color_rows only ever sets a
        # *minimum* on the scroll area (_MIN_VISIBLE_COLOR_ROWS worth of rows),
        # never a maximum, so the panel is free to grow into the column.
        self.color_scroll = QScrollArea()
        self.color_scroll.setObjectName("colorScroll")
        self.color_scroll.setWidget(self.color_rows)
        self.color_scroll.setWidgetResizable(True)
        self.color_scroll.setFrameShape(QFrame.Shape.NoFrame)
        # Horizontal scrolling is off so the swatch column cannot scroll out of
        # view; a label longer than the column truncates instead, and nothing
        # offers the rest of it on hover -- see the module docstring. The full
        # name of an ant is still readable in the Stats panel's dropdown.
        self.color_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.color_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        colors_layout.addWidget(self.color_scroll, 1)

        # The one affordance the "overrides survive everything" decision costs.
        # Clear, a preset load and a rule edit no longer wipe a picked colour, so
        # the only way back to the derived ramp is to ask for it. It sits at the
        # bottom of the panel rather than in the picker: it resets every state at
        # once, and a popup that exists per state is the wrong place for an
        # all-or-nothing action.
        self.reset_colors_button = QPushButton("reset colours")
        self.reset_colors_button.setObjectName("resetColorsButton")
        self.reset_colors_button.setEnabled(False)
        colors_layout.addWidget(self.reset_colors_button)
        # The column ends with Colors. Zoom used to sit below it in a group box of
        # its own, which spent a strip of a column that Rules and the legend
        # already share for three widgets nobody looks at while zooming -- and put
        # them three hundred pixels from the canvas they change. Zoom now floats
        # over the canvas; see _build_zoom_overlay.
        #
        # Stretch 1 and no trailing spacer: as the last thing in the column, the
        # Colors panel owns the column's leftover height. A stretch spacer used to
        # sit here and win that competition -- the panel hugged its own rows while
        # a hundred pixels of empty column sat under a legend that was already
        # showing a scrollbar for want of room.
        layout.addWidget(colors, 1)
        return column

    def _build_zoom_overlay(self) -> None:
        """The zoom control, floating over the canvas's bottom-right corner.

        Built here and handed to the view rather than built inside GridView, so
        that every widget in the window is still created by the window: the
        controller connects to ``window.zoom_in_requested`` exactly as it always
        did, and does not care which widget the button turned out to live in.
        """
        self.zoom_overlay = ZoomOverlay(self.grid_view.viewport())
        self.grid_view.set_zoom_overlay(self.zoom_overlay)
        self.zoom_in_button = self.zoom_overlay.zoom_in_button
        self.zoom_out_button = self.zoom_overlay.zoom_out_button
        self.zoom_label = self.zoom_overlay.zoom_label

    def _build_color_picker(self) -> None:
        """The colour wheel that floats beside a legend swatch.

        Built here, parented to the window, and left hidden: one instance for the
        life of the window rather than one per pick. ``Qt.WindowType.Popup`` makes
        it a top-level surface, so it costs the legend no layout space and Qt owns
        its dismissal, exactly as the zoom overlay costs the canvas none.

        Its commit is forwarded as this window's own intent signal rather than
        handed to the controller here: the view still never acts on a colour, it
        only reports one was chosen.
        """
        self.color_picker = ColorPicker(self)
        self.color_picker.color_committed.connect(self.color_committed.emit)

    # ------------------------------------------------------------------- wire
    def _wire_ui(self) -> None:
        self.preset_combo.currentIndexChanged.connect(
            lambda: self.preset_selected.emit(self.preset_combo.currentData())
        )
        self.ant_type_combo.currentIndexChanged.connect(
            lambda: self.ant_type_selected.emit(self.ant_type_combo.currentData())
        )
        self.apply_rule_button.clicked.connect(
            lambda: self.rule_string_applied.emit(self.rule_input.toPlainText())
        )
        self.play_button.clicked.connect(self.start_requested.emit)
        self.pause_button.clicked.connect(self.pause_requested.emit)
        self.stop_button.clicked.connect(self.stop_requested.emit)
        self.step_button.clicked.connect(self.step_requested.emit)
        self.reset_button.clicked.connect(self.reset_requested.emit)
        self.steps_spin.valueChanged.connect(self.steps_per_tick_changed.emit)
        self.add_ant_button.clicked.connect(self._emit_place_ant)
        self.ant_select_combo.currentIndexChanged.connect(self._emit_ant_selected)
        self.zoom_in_button.clicked.connect(self.zoom_in_requested.emit)
        self.zoom_out_button.clicked.connect(self.zoom_out_requested.emit)
        self.reset_colors_button.clicked.connect(self.reset_colors_requested.emit)
        self.heatmap_check.toggled.connect(self.heatmap_toggled.emit)
        # Both ways of ending an edit: Enter in the field, and clicking away from it.
        # An unchanged text is a no-op one layer down, so firing twice costs nothing.
        self.heat_range_edit.returnPressed.connect(self._emit_heat_range)
        self.heat_range_edit.editingFinished.connect(self._emit_heat_range)

    def _emit_heat_range(self) -> None:
        """Forward the range field exactly as it stands -- no tidying, no guessing."""
        self.heat_range_applied.emit(self.heat_range_edit.text())

    def _emit_place_ant(self) -> None:
        facing = self.facing_combo.currentData()
        if facing is not None:
            self.place_ant_requested.emit(self.x_spin.value(), self.y_spin.value(), int(facing))

    def _emit_ant_selected(self) -> None:
        """Forward the stats dropdown's choice as an ant id.

        `currentData()` is None while the combo is empty -- no ants placed, or a
        rebuild in progress -- and there is no ant to describe then, so the
        signal stays quiet rather than emitting a meaningless -1.
        """
        ant_id = self.ant_select_combo.currentData()
        if ant_id is not None:
            self.ant_selected.emit(int(ant_id))

    # ---------------------------------------------------------------- setters
    def set_running(self, running: bool) -> None:
        """Play is the only transport button that stays enabled while running."""
        self.play_button.setEnabled(not running)
        self.pause_button.setEnabled(running)
        self.stop_button.setEnabled(running)
        self.step_button.setEnabled(not running)

    def set_status(self, message: str) -> None:
        self.status_label.setText(message)

    def set_step_display(self, step: int) -> None:
        """Current tick count, separate from the Steps-per-tick spinner."""
        self.step_count_label.setText(f"t={step}")

    def set_rule_text(self, text: str) -> None:
        self.rules_text.setPlainText(text)

    def set_rule_string(self, text: str) -> None:
        """Load *text* into the editable box without implying the user typed it."""
        self.rule_input.setPlainText(text)

    def set_grammar_hint(self, text: str) -> None:
        self.grammar_label.setText(text)

    def set_ant_types(self, entries: list[tuple[str, str]], current: str | None = None) -> None:
        """Populate the AntType combo. Item data is the *visitor* class name."""
        self.ant_type_combo.blockSignals(True)
        self.ant_type_combo.clear()
        for label, visitor_name in entries:
            self.ant_type_combo.addItem(label, visitor_name)
        if current:
            index = self.ant_type_combo.findData(current)
            if index >= 0:
                self.ant_type_combo.setCurrentIndex(index)
        self.ant_type_combo.blockSignals(False)

    def set_facings(self, entries: list[tuple[str, int]], current: int | None = None) -> None:
        """Populate the facing combo. Item data is the direction index 0..3."""
        self.facing_combo.blockSignals(True)
        self.facing_combo.clear()
        for label, direction in entries:
            self.facing_combo.addItem(label, direction)
        if current is not None:
            index = self.facing_combo.findData(current)
            if index >= 0:
                self.facing_combo.setCurrentIndex(index)
        self.facing_combo.blockSignals(False)

    def set_color_rows(self, rows: list[tuple[str, str, ColorKey | None]]) -> None:
        """(label, hex, key) triples -> one row per triple. Rebuilds the whole block.

        The third field is what makes a row *pickable*: the ColorKey for whatever
        that colour is -- a state, the canvas, an ant head. ``None`` is left for a
        row that has no colour of its own, which in practice means a section header
        ("cells", "ant heads (4)"): those rows print an empty hex and get no swatch
        at all, so there is nothing to press. A row with a swatch always has a key,
        and the view never acts on the press -- it only forwards it as
        ``color_requested``.

        Each row is a real QWidget whose children are the label and the swatch,
        not a bare QHBoxLayout added to the panel, and that distinction is the
        bug this replaced. `takeAt()` removes a row from the layout but does not
        destroy it: a QLayout is not a QObject, so it is never notified when its
        parent widget goes away, and the QLabels and swatches it `new`-ed (which
        have no widget parent of their own) survive, still visible, parked at the
        panel's origin at the layout's default geometry. Every rebuild therefore
        painted a fresh set on top of the last -- "state 1" stacked over "state
        2" over an ant's name. Rows are widgets so there is exactly one thing to
        delete per row.
        """
        self.close_color_picker()
        self._clear_color_rows()
        for label, hex_color, key in rows:
            row, swatch = self._build_color_row(label, hex_color, key)
            self._color_layout.addWidget(row)
            if swatch is not None:
                self._swatches[swatch.key] = swatch
        # Trailing spacer so a panel taller than its legend leaves the slack at
        # the bottom instead of sharing it out between the rows: without it
        # QVBoxLayout stretches every row, and a two-row legend becomes two fat
        # bands with a 16px swatch floating in the middle of each.
        self._color_layout.addStretch(1)
        self._fit_color_scroll()

    def _build_color_row(
        self, label: str, hex_color: str, key: ColorKey | None = None
    ) -> tuple[QWidget, _ColorSwatch | None]:
        """One row: name on the left, colour swatch on the right.

        An empty *hex_color* marks a section header ("cells", "ant heads")
        rather than a colour, so it gets no swatch -- a row with no swatch reads
        as a heading, whereas a row painted with an undefined colour just looks
        broken. Any row that does have a colour is pressable: the canvas and the
        ant markers are as much the user's colours as the states are, and a swatch
        you can look at but not change is the half feature.

        The label goes into the row's layout in every case, headers included.
        Adding it to the layout is what parents it *through the layout*; a label
        that is only parented to the row and never added to the row's layout is
        left at the layout's default geometry with no height budget, and a
        heading done that way drew straight over the state row below it.

        Returns the row and, when the row is pickable, the swatch -- so the
        window can find that swatch again when it comes to park a picker beside
        it. The swatch carries its own key; the return value only saves a lookup.
        """
        row = QWidget(self.color_rows)
        row.setObjectName("colorRow")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)

        text = QLabel(label, row)
        # No word wrap: a wrapping label trades width for height, and
        # heightForWidth then competes with the fixed-height swatch, so the two
        # halves of a row stop lining up. Ignored horizontal policy means a long
        # ant name truncates instead of pushing the panel wider, and there is no
        # tooltip to hand back the rest: this row is deleted and rebuilt whenever
        # the ruleset gains a state or an ant is placed, and Qt answers a widget
        # appearing under a still cursor with a fresh tooltip window -- a stack of
        # pop-ups too quick to read, over a panel that is never still.
        text.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row_layout.addWidget(text, 1)

        if not hex_color:
            font = text.font()
            font.setBold(True)
            text.setFont(font)
            return row, None

        if key is None:
            # A colour with nowhere to go. Kept as a plain QFrame rather than a
            # pressable swatch that reports nothing: one that looks pickable and
            # is not is worse than one that plainly is not.
            swatch: QFrame = QFrame(row)
        else:
            pickable = _ColorSwatch(key, row)
            pickable.pressed.connect(self.color_requested.emit)
            swatch = pickable

        swatch.setObjectName("colorSwatch")
        swatch.setFixedSize(34, 16)
        swatch.setStyleSheet(f"background-color: {hex_color}; border: 1px solid #444;")
        row_layout.addWidget(swatch)
        return row, (swatch if isinstance(swatch, _ColorSwatch) else None)

    def _clear_color_rows(self) -> None:
        """Drop every row, layout slot and widget alike.

        `setParent(None)` before `deleteLater()` is not redundant. deleteLater
        only runs when the event loop gets to it, and this panel is rebuilt
        synchronously -- the controller's constructor rebuilds it several times
        before `exec()` ever starts. Unparenting is immediate: the row leaves the
        parent's child list and stops painting right then, so there is no window
        where two generations of labels sit on top of each other.

        The swatch lookup goes with the rows, not with the layout: an entry there
        is a pointer to a widget that has just been deleted, and the only thing
        the picker does with it is ask where on screen to park itself.
        """
        self._swatches.clear()
        while self._color_layout.count():
            item = self._color_layout.takeAt(0)
            row = item.widget()
            if row is not None:
                row.setParent(None)
                row.deleteLater()

    def _fit_color_scroll(self) -> None:
        """Give the legend's scroll area a floor, and let it grow past it.

        The panel is the expanding item in its column, so it takes whatever
        vertical space is left over next to Rules: a short window scrolls, a tall
        window shows the whole legend with room to spare. The only number set here
        is the *minimum* -- _MIN_VISIBLE_COLOR_ROWS worth of rows -- which is what
        keeps a long legend from being squeezed down to nothing while the Rules
        panel above it keeps its full height. Nothing sets a maximum any more:
        that used to be the whole panel's height, which pinned the legend to its
        own content and left the rest of the column empty (and, since the group
        box's chrome comes out of the same budget, usually left it scrolling with
        empty space below it).
        """
        spacing = self._color_layout.spacing()
        heights: list[int] = []
        for index in range(self._color_layout.count()):
            row = self._color_layout.itemAt(index).widget()
            if row is None:  # the trailing spacer, which has no height to count
                continue
            heights.append(row.sizeHint().height())
        visible = heights[:_MIN_VISIBLE_COLOR_ROWS]
        floor = sum(visible) + spacing * max(len(visible) - 1, 0)
        self.color_scroll.setMinimumHeight(floor)

    # ------------------------------------------------------------------ colour
    def open_color_picker(self, key: ColorKey, current_hex: str) -> bool:
        """Park the wheel beside the pressed row's swatch, seeded from its colour.

        Where the popup goes is a view concern, exactly like the zoom overlay's
        corner: the controller says which colour slot is being recoloured and
        nothing about pixels. Returns False when the legend has no row for that
        slot -- which happens if the ruleset or the ant roster changed underneath an
        open pick, and the honest answer then is that there is nothing to park a
        picker beside.
        """
        swatch = self._swatches.get(key)
        if swatch is None:
            return False
        self.color_picker.open_for(key, current_hex, swatch)
        return True

    def close_color_picker(self) -> None:
        """Dismiss an open picker without applying it.

        Called on every legend rebuild, and that is not cosmetic: the popup is
        anchored to a swatch the rebuild deletes, so a picker left open would be
        pointing at freed memory by the time it closed.
        """
        if self.color_picker.is_picking:
            self.color_picker.cancel()

    def set_colors_customized(self, customized: bool) -> None:
        """Enable "reset colours" only when there is something to reset."""
        self.reset_colors_button.setEnabled(customized)

    def set_heatmap_enabled(self, enabled: bool) -> None:
        """Put the heat-map box where the model's mode is, without answering for it.

        The box is the usual way that mode changes, but it is not the only one:
        the model owns the mode so that it survives a Clear and a preset reload,
        so the box has to be able to follow the model as well as lead it. Signals
        are blocked for exactly one reason -- this is a sync, and a sync that
        announces itself as a click would send the controller a change it just
        made, which is how a mode switch becomes a loop.
        """
        wanted = bool(enabled)
        if self.heatmap_check.isChecked() == wanted:
            return
        self.heatmap_check.blockSignals(True)
        self.heatmap_check.setChecked(wanted)
        self.heatmap_check.blockSignals(False)

    def heatmap_enabled(self) -> bool:
        """What the box currently shows -- what the tests read back."""
        return self.heatmap_check.isChecked()

    def set_heat_range_visible(self, visible: bool) -> None:
        """Show ``range(x) =`` only while the heat map is being drawn.

        The row travels with the checkbox rather than being enabled and disabled: a
        scale for a ramp that is off has nothing to scale, and a greyed-out field is
        a field the eye still has to pass over.
        """
        self.heat_range_row.setVisible(bool(visible))

    def heat_range_visible(self) -> bool:
        """What the panel currently offers -- what the tests read back."""
        return self.heat_range_row.isVisibleTo(self)

    def set_heat_range_expression(self, expression: str) -> None:
        """Put the field to the range the model is running, without answering for it.

        Two paths reach the field: the user types it, and the model reports it -- after
        a rejected edit, which has to put the field back to what the canvas is
        actually doing, or the panel would be showing an arithmetic that is not in
        force. Signals are blocked for that one reason: this is a sync, and a sync
        that announces itself as an edit sends the controller a change it just made.
        """
        if self.heat_range_edit.text() == expression:
            return
        self.heat_range_edit.blockSignals(True)
        self.heat_range_edit.setText(expression)
        self.heat_range_edit.blockSignals(False)

    def heat_range_expression(self) -> str:
        """What the field currently holds -- what the tests read back."""
        return self.heat_range_edit.text()

    def set_ant_choices(self, choices: list[tuple[str, int]], current: int | None = None) -> None:
        """Populate the Stats panel's ant dropdown with (label, ant_id) pairs.

        Rebuilt only when the contents actually change: this runs on every tick,
        and clear-and-refill sixty times a second wastes time and snatches the
        popup away from a user who has it open. Item data is the ant id, so
        *current* reselects the ant the controller is describing without the
        repopulation reading back to the controller as a user choice.
        """
        pairs = [(label, int(ant_id)) for label, ant_id in choices]
        existing = [
            (self.ant_select_combo.itemText(i), int(self.ant_select_combo.itemData(i)))
            for i in range(self.ant_select_combo.count())
        ]
        self.ant_select_combo.blockSignals(True)
        if existing != pairs:
            self.ant_select_combo.clear()
            for label, ant_id in pairs:
                self.ant_select_combo.addItem(label, ant_id)
        if current is not None:
            index = self.ant_select_combo.findData(current)
            if index >= 0:
                self.ant_select_combo.setCurrentIndex(index)
        self.ant_select_combo.blockSignals(False)

    def set_world_stats(self, rows: list[tuple[str, str]]) -> None:
        """The world half of the Stats panel: (label, value), top to bottom."""
        self._world_rows.set_rows(rows)

    def set_ant_stats(self, rows: list[tuple[str, str]]) -> None:
        """The selected ant's half, as (label, value), top to bottom.

        The controller owns the wording -- including what the panel says when
        there is no ant to describe. The view only lays the rows out.
        """
        self._ant_rows.set_rows(rows)

    def set_zoom_display(self, zoom: float) -> None:
        self.zoom_label.setText(f"{zoom * 100:.0f}%")
