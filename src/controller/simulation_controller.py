"""Glue between MainWindow and LangtonAntModel.

Responsibilities, and nothing else:

* translate intent signals into model calls
* run the QTimer that drives animation
* translate `Notification(Changed, step)` into view updates
* keep the AntType combo and the read-only rule panels consistent with the
  model, while leaving the editable rule box's own text to the person typing it

The QTimer lives here rather than in the view because *when* to advance the
world is policy, and policy belongs in the controller. That also means the
whole controller is testable without a timer: call :meth:`on_step` directly.

Painting strategy: on a tick we repaint only cells whose state changed
(``set_cell``), not the viewport. Two details make that correct rather than
merely fast:

* A cell whose state cycles back to 0 must be *removed*, not left painted, so
  ``set_cell`` handles state 0 as a clear. Presets like LRU leave as few as 4
  painted cells out of 10 touched ones, where the difference is visible.
* We diff against the states we painted last time, because World has no
  "cells that changed this tick" accessor and rescanning every touched cell
  each tick would cost more than the simulation itself.

Heat-map mode (``LangtonAntModel.heatmap_enabled``) reuses that machinery with
one substitution: a cell is coloured by its ``visit_count`` instead of its
``state``. The journal is unchanged, because ``World.step_cell`` journals every
cell it touched -- which is precisely the set of cells whose visit count moved.
What heat mode adds is a second reason to repaint, and it is the point of the
ramp: a cell's colour is interpolated between one visit and the run's busiest
cell, so the moment the busiest cell moves, the cells already on screen are being
measured against a scale that has moved with it. ``World`` keeps that maximum per
step, in the same call that counts the visit, so the scale can never fall behind
the pattern it colours; the pass that follows it (``_rescale_heat_map``) is the
only one a tick makes over the whole pattern, and it paints just the cells whose
colour the new scale changes.

The third reason to repaint is the range function -- the ``range(x) = ...`` the
Colors panel edits (``LangtonAntModel.set_heat_range``). It is the user saying how
far apart two visit counts *mean* to be: ``x`` is linear, ``log(x)`` separates a
spiral's halving rings, ``pow(x, 0.25)`` favours the quiet cells. Changing it is
another ``COLORS_CHANGED``, so it goes down the same full-repaint path as a picked
colour, and the ramp cache is dropped for it for the same reason it is dropped when
the scale's top moves: the arithmetic behind a count's colour has changed.
"""

from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import QTimer

from model.ants import DIRECTION_NAMES
from model.heat_range import DEFAULT_HEAT_RANGE, HeatRangeError
from model.langton_model import LangtonAntModel
from model.presets import ALL_VISITOR_NAMES, get_preset, visitor_label
from model.rule_parser import grammar_for, is_valid_rule_string, rules_to_string
from model.rules import DEFAULT_RULE_STRINGS, RuleError
from utility.color_keys import ColorKey
from utility.observer import Changed, Notification
from utility.palette import heat_color
from view.grid_view import AntMarker
from view.main_window import MainWindow

#: Colours for states 1..n, derived from the current ruleset length.
_Palette = tuple[str, ...]

#: The order the Stats panel lists per-rule tallies in, and the only order it
#: lists them in. A Counter's keys arrive in first-seen order, which changes
#: mid-run as an ant starts using a new state -- rows that reshuffle sixty times
#: a second cannot be read, so the tallies are listed in this fixed order and
#: zeroed where the ruleset mentions a symbol that has not been used yet.
_RULE_SYMBOL_ORDER: tuple[str, ...] = ("L", "R", "S", "U", "N")

#: The macro grammar, spelled out once in the read-only Rules panel. Kept here
#: rather than in the view so the text shown is next to the code that parses it
#: (model/rule_macro.py), and cannot describe a syntax the parser does not have.
_MACRO_HINT = "groups repeat: (RL)3 = RLRLRL, R3L = RRRL, ((RR)2L)2 = RRRRLRRRRL"


class SimulationController:
    """Owns the timer and both ends of the wiring."""

    def __init__(
        self,
        window: MainWindow,
        model: LangtonAntModel | None = None,
        preset_key: str = "langton",
        tick_interval_ms: int = 16,
    ) -> None:
        self.window = window
        self.model = model or LangtonAntModel()
        self.preset_key = preset_key
        self.tick_interval_ms = tick_interval_ms

        #: What the canvas is holding for each painted cell, keyed by position: the
        #: exact colour last drawn there, in either colouring. Diffing on the colour
        #: rather than on the state or the visit count behind it is what lets a
        #: rescaled heat map skip the cells whose colour did not really move, and the
        #: colour is the only part of the entry a reader can see anyway. The two modes
        #: never share an entry, because switching modes runs a full repaint, which
        #: empties this first.
        self._painted: dict[tuple[int, int], str] = {}
        #: A step() of N ticks emits N TICKED notifications; the view only needs
        #: the world as it stands at the end. _run_steps batches them, and these
        #: two fields are how the notification handler knows to wait. Depth is a
        #: counter, not a flag, so a batch nested inside another (a preset loaded
        #: from a tick handler, say) cannot end early.
        self._batch_depth = 0
        self._batch_pending = False
        #: The bounds the camera was last fitted to. Comparing against it is the
        #: whole diff: the scene rect must not be re-set on a tick that changed
        #: nothing, because that churns the scrollbars and invalidates the view.
        self._last_bounds: tuple[int, int, int, int] | None = None
        self._palette: _Palette = ()
        #: The visit count of the run's busiest cell -- which is the top of the heat
        #: ramp, since that cell gets the hottest colour and a cell visited once gets
        #: the coldest. Read off ``World``, which keeps the number per step, so the
        #: scale is the run: it cannot be left describing a pattern the run has
        #: outgrown, and no scan over the cells is needed to answer one number.
        self._heat_scale: int = 0
        #: Visit count -> ramp colour, valid for as long as ``_heat_scale`` and the
        #: range function hold still. A rescale walks every touched cell and most of
        #: them ask the same few questions, and a ramp colour is an hsv conversion
        #: rather than a lookup. Dropped whenever either moves, since those are the two
        #: things that can change what a count is painted with.
        self._heat_colors: dict[int, str] = {}
        #: The range function those cached colours were produced with, remembered by
        #: its spelling so a change is noticed without comparing callables. Swapping
        #: ``x`` for ``log(x)`` recolours every cell the same way moving the scale's
        #: top does, which is why the cache cannot outlive it.
        self._heat_range_expression: str = DEFAULT_HEAT_RANGE
        #: That function, ready to hand the palette: None for the identity range, the
        #: model's compiled callable for anything else. Held beside the spelling it came
        #: from so a paint path never has to wonder which of the two is current.
        self._heat_transform: Callable[[float], float] | None = None
        #: The ant the Stats panel describes. None whenever the world has no
        #: ants; _resolve_selected_ant_id keeps it pointing at a live ant.
        self._selected_ant_id: int | None = None

        self.timer = QTimer(self.window)
        self.timer.setInterval(tick_interval_ms)
        self.timer.timeout.connect(self._tick)

        self._connect_view()
        self._connect_model()
        self._sync_ant_type_combo()
        self._sync_facing_combo()
        # The model owns the mode, so the box is told where it starts rather than
        # being trusted to default to the same place the model does. The range field
        # and its visibility come from the model for the same reason: the expression
        # outlives a Clear and a preset reload, so the panel follows, not leads.
        self.window.set_heatmap_enabled(self.model.heatmap_enabled)
        self.window.set_heat_range_visible(self.model.heatmap_enabled)
        self.window.set_heat_range_expression(self.model.heat_range.expression)
        self.load_preset(preset_key)

    # ------------------------------------------------------------------ wiring
    def _connect_view(self) -> None:
        w = self.window
        w.preset_selected.connect(self.on_preset)
        w.ant_type_selected.connect(self.on_ant_type)
        w.rule_string_applied.connect(self.on_rule_string)
        w.start_requested.connect(self.on_start)
        w.pause_requested.connect(self.on_pause)
        w.stop_requested.connect(self.on_stop)
        w.step_requested.connect(self.on_step)
        w.steps_per_tick_changed.connect(self.on_steps_per_tick)
        w.place_ant_requested.connect(self.on_place_ant)
        w.reset_requested.connect(self.on_reset)
        w.ant_selected.connect(self.on_ant_selected)
        w.zoom_in_requested.connect(self.on_zoom_in)
        w.zoom_out_requested.connect(self.on_zoom_out)
        w.color_requested.connect(self.on_color_requested)
        w.color_committed.connect(self.on_color_committed)
        w.reset_colors_requested.connect(self.on_reset_colors)
        w.heatmap_toggled.connect(self.on_heatmap)
        w.heat_range_applied.connect(self.on_heat_range)

    def _connect_model(self) -> None:
        """One Subject, one handler, dispatched on the Changed enum.

        The model deliberately has a single subject rather than one per kind of
        change (see model/README.md), so the enum decides what to refresh:
        TICKED repaints cells + stats, RULES_CHANGED also rebuilds the palette
        and wipes the canvas, COLORS_CHANGED repaints without touching the
        world, ANTS_CHANGED refreshes the ant panels and the markers.
        """
        self.model.subject.register(self._on_notification)

    # ----------------------------------------------------------- model -> view
    def _on_notification(self, notification: Notification) -> None:
        if notification.what is Changed.TICKED:
            if self._batch_depth:
                self._batch_pending = True
                return
            self._sync_view()
        elif notification.what is Changed.RULES_CHANGED:
            self._rebuild_palette()
            self._sync_canvas_colour()
            self.window.grid_view.clear_all()
            self._painted.clear()
            # No cells, so no history: the heat scale has to fall back with them,
            # or the Stats panel would keep promising a ramp the empty canvas is
            # not drawn on.
            self._sync_heat_scale()
            self._last_bounds = None
            self._sync_markers()
            self._sync_stats()
            self._sync_static_panels()
        elif notification.what is Changed.ANTS_CHANGED:
            self._sync_markers()
            self._sync_stats()
            # The legend names each ant head by its marker colour, so placing or
            # clearing an ant changes the legend too. Missing this is what left
            # the Colors panel listing ants that no longer exist.
            self._sync_colour_rows()
        elif notification.what is Changed.COLORS_CHANGED:
            self._rebuild_palette()
            self._sync_canvas_colour()
            self._repaint_all_cells()
            # Markers are recoloured too: an ant-head swatch goes out through this
            # same notification, and the arrows are the only place that colour is
            # visible besides its legend row.
            self._sync_markers()
            # Recolouring changes what the legend says just as much as what the
            # canvas shows, and this is the one path where the palette moves
            # without RULES_CHANGED or ANTS_CHANGED running alongside it.
            self._sync_colour_rows()
            # ... and what the Stats panel says. The world has not moved, so no
            # number here changes, except the busiest-cell row -- in heat-map mode
            # that number *is* the top of the ramp the canvas was just painted with,
            # and this branch is how the mode is switched on.
            self._sync_stats()

    # ---------------------------------------------------------------- handlers
    def on_preset(self, key: str) -> None:
        try:
            # Validates the key the dropdown offered. load_preset looks it up
            # again; a bad key must report to the status line, not raise.
            get_preset(key)
        except KeyError as error:
            self.window.set_status(str(error))
            return
        self.load_preset(key)

    def load_preset(self, key: str) -> None:
        """Install a preset: visitor, rule string, and its ant placements.

        Order matters. set_visitor_type can reject nothing, but set_rule_string
        can raise, and it must be validated against the *new* visitor -- a
        3-symbol preset on a NormalAnt is a grammar error, which is exactly why
        presets carry their visitor name.
        """
        preset = get_preset(key)
        self.preset_key = key

        self.timer.stop()
        self.model.reset()
        self.model.set_visitor_type(preset.visitor_name)
        try:
            self.model.set_rule_string(preset.rule_string)
        except RuleError as error:
            # Unreachable while the preset suite passes; if a preset drifts away
            # from its grammar we say so instead of leaving a half-loaded world.
            self.window.set_status(f"Preset {preset.label} is broken: {error}")
            return

        for placement in preset.ants:
            self.model.add_ant(placement.x, placement.y, placement.direction)

        self._sync_ant_type_combo()
        self._sync_rule_input_box()
        self._sync_static_panels()
        self._repaint_all_cells()
        self._sync_markers()
        self._sync_stats()
        self.window.set_step_display(self.model.step_count)
        self.window.set_running(False)
        self.window.set_status(preset.note or f"Loaded {preset.label}")

    def on_ant_type(self, visitor_name: str) -> None:
        """Switch the ant type, keeping the ants and their positions.

        The rule string often has to change too: `S` is not valid for a
        ColorAnt, and a NormalAnt accepts exactly two symbols. Only re-commit
        the rules when the current string is actually invalid for the new
        visitor -- re-committing a valid one would clear a world that did not
        need clearing, since setting rules resets by definition.
        """
        previous = self.model.visitor_name
        self.model.set_visitor_type(visitor_name)

        current = self.model.rule_string
        if not is_valid_rule_string(current, visitor_name):
            fallback = DEFAULT_RULE_STRINGS[visitor_name]
            self.model.set_rule_string(fallback)
            # The ruleset is now the new type's default, not what was in the box,
            # so the box has to follow -- this is a controller-side change.
            self._sync_rule_input_box()
            self.window.set_status(
                f"{visitor_label(visitor_name)} ant cannot use {current!r}: "
                f"{grammar_for(visitor_name).describe_length()} of "
                f"{grammar_for(visitor_name).describe_symbols()}. "
                f"Switched the rules to {fallback}."
            )
        else:
            self.window.set_status(
                f"Ant type {visitor_label(previous)} -> "
                f"{visitor_label(visitor_name)}, rules {current} kept."
            )

        self._rebuild_palette()
        self._repaint_all_cells()
        self._sync_ant_type_combo()
        self._sync_static_panels()
        self._sync_markers()
        self._sync_stats()

    def on_rule_string(self, text: str) -> None:
        """Commit the rule box. This is the validation-on-commit path.

        A rejected string leaves the world untouched (LangtonAntModel.set_rule_string
        parses before it mutates), so the canvas keeps showing the last valid
        ruleset and the status line explains the rejection.

        A accepted one leaves the box untouched too, and for the same reason: the
        text in it is the user's own spelling, and its macro expansion belongs in
        the read-only panel and this status line, not in the editor.
        """
        try:
            self.model.set_rule_string(text)
        except RuleError as error:
            # Deliberately do not touch the editable box here: the user's text
            # is what they need in order to fix the typo. Only the read-only
            # panels refresh, so they can see which ruleset is still live.
            self.window.set_status(f"Rejected: {error}")
            self._sync_rules_display()
            return
        self._sync_rules_display()
        self._sync_markers()
        self._sync_stats()
        self.window.set_step_display(self.model.step_count)

        name = self.model.rule_name
        flat = self.model.rule_string
        # Both spellings when they differ, so the line reports the ruleset that
        # is actually installed and not merely the characters that were typed.
        spelled = name if name == flat else f"{name} = {flat}"
        self.window.set_status(
            f"Rules set to {spelled} "
            f"({self.model.world.state_count} states); world cleared."
        )

    def on_start(self) -> None:
        if self.model.ant_count == 0:
            self.window.set_status("Nothing to run: place an ant first.")
            return
        self.window.set_running(True)
        self.timer.start()

    def on_pause(self) -> None:
        self.timer.stop()
        self.window.set_running(False)

    def on_stop(self) -> None:
        self.timer.stop()
        self.window.set_running(False)

    def on_step(self) -> None:
        """One tick, manually. Timer stays off.

        Steps-per-tick applies here too, so "Steps: 50" means the same thing
        whether you press Step once or watch 50 ticks fly by.
        """
        self._run_steps(self.steps_per_tick)

    def on_steps_per_tick(self, value: int) -> None:
        self._steps_per_tick = max(1, value)

    @property
    def steps_per_tick(self) -> int:
        return getattr(self, "_steps_per_tick", 1)

    def on_place_ant(self, x: int, y: int, direction: int) -> None:
        ant = self.model.add_ant(x, y, direction)
        self.window.set_status(
            f"Placed {ant.label} facing {ant.direction_name} at ({x}, {y})"
        )

    def on_ant_selected(self, ant_id: int) -> None:
        """The Stats panel's dropdown picked which ant head to describe.

        Deliberately quiet in the status line: `_sync_stats` runs on every tick,
        so a message written here would reappear sixty times a second and bury
        everything else the status line is for. The panel itself is the feedback.
        """
        self._selected_ant_id = int(ant_id)
        self._sync_stats()

    def on_reset(self) -> None:
        """Clear, meaning: empty canvas, no ants, current rules kept.

        Deliberately does *not* reload the preset's roster. The wireframe's
        button is labelled "Clear", and the model exposes reset_ants (keep
        rules, put ants back) separately from reset (wipe everything); neither
        means "silently re-run the preset".
        """
        self.timer.stop()
        self.model.clear_ants()
        self.model.world.clear()
        self._painted.clear()
        # The visit history went with the cells, so the heat scale has to fall
        # back with them rather than keep describing a run that no longer exists.
        self._sync_heat_scale()
        self._last_bounds = None
        self.window.grid_view.clear_all()
        self.window.set_step_display(self.model.step_count)
        self.window.set_running(False)
        self._sync_stats()
        self.window.set_status("Cleared")

    def on_zoom_in(self) -> None:
        self._apply_zoom(self.window.grid_view.zoom_in())

    def on_zoom_out(self) -> None:
        self._apply_zoom(self.window.grid_view.zoom_out())

    def on_color_requested(self, key: ColorKey) -> None:
        """A legend swatch was pressed, so ask the view to open the wheel.

        The picker is the view's widget and the view decides where it goes -- the
        same division the zoom overlay uses. What the controller adds is the colour
        to seed it with, read from the model rather than from the swatch's
        stylesheet: the legend is a rendering of the model's colours, and a picker
        seeded from the rendering would be copying its own output. Each kind is
        read from the model call that owns it, which is also where the legend row
        gets its colour, so the two cannot drift apart.
        """
        current = self._color_for_key(key)
        if self.window.open_color_picker(key, current):
            self.window.set_status(f"Picking the colour for {key.describe()}.")
        else:
            # Reachable: the ruleset or the ant roster can change between the press
            # and the handler (a preset load rebuilds the legend), and a row that is
            # not there has nowhere to put the wheel. Saying so beats a no-op.
            self.window.set_status(f"No swatch on screen for {key.describe()}.")

    def on_color_committed(self, key: ColorKey, hex_color: str) -> None:
        """The picker closed on a colour. The model decides whether that counts.

        Deliberately no repaint here. Each setter emits COLORS_CHANGED, and
        ``_on_notification`` already does the whole job -- rebuild the palette,
        repaint every painted cell, recolour the canvas and the ant markers,
        rewrite the legend. Repainting from both ends is how a picker that commits
        on close turns into a double repaint, and the step counter and the cells
        are left entirely alone because recolouring is not a simulation event.
        """
        try:
            if key.is_state:
                applied = self.model.set_cell_color(key.index, hex_color)
            elif key.is_blank:
                applied = self.model.set_blank_color(hex_color)
            elif key.is_ant:
                applied = self.model.set_ant_color(key.index, hex_color)
            else:
                applied = False
        except ValueError:
            # Only a hand-built key or a bug in the wheel can get here; the picker
            # writes #rrggbb and nothing else.
            self.window.set_status(f"{hex_color!r} is not a colour I can paint with.")
            return

        if applied:
            self.window.set_status(f"{key.describe()} recoloured to {hex_color}.")
        else:
            self.window.set_status(f"Nothing to recolour: there is no {key.describe()}.")

    def _color_for_key(self, key: ColorKey) -> str:
        """The colour a key has right now, from the model that owns it."""
        if key.is_blank:
            return self.model.blank_color()
        if key.is_ant:
            return self.model.ant_color(key.index)
        return self.model.cell_color(key.index)

    def on_reset_colors(self) -> None:
        """Back to the derived colours. Emits COLORS_CHANGED when there were any."""
        if not self.model.has_custom_colors():
            self.window.set_status("No custom colours to reset.")
            return
        self.model.reset_color_overrides()
        self.window.set_status("Colours reset to the ones derived from the rules.")

    def on_heatmap(self, enabled: bool) -> None:
        """Colour the canvas by visit count instead of by state.

        As thin as the colour-commit handler, and for the same reason: the
        model's setter emits ``COLORS_CHANGED``, and ``_on_notification`` already
        does the whole job -- read the ramp's top end off the run, repaint every
        visited cell, rewrite the legend so it names the ramp it has just replaced.
        Painting from both ends is how one click turns into two passes over the
        pattern, and the step counter and the cells are left alone because a heat map
        is the same run read a different way.
        """
        if not self.model.set_heatmap_enabled(enabled):
            # The box and the model already agreed, so the only work here is to
            # make sure the box still says what the model means, and to say so.
            self.window.set_heatmap_enabled(self.model.heatmap_enabled)
            self.window.set_status(
                f"Heat map already {'on' if self.model.heatmap_enabled else 'off'}."
            )
            return

        # The box follows the model either way it changed. When the user clicked it
        # that is a no-op, and when the model moved for another reason -- a future
        # preset carrying a viewing preference, a test, a key binding -- a box left
        # showing the old mode is a control that lies about the canvas.
        self.window.set_heatmap_enabled(self.model.heatmap_enabled)
        # The range field belongs to the ramp, so it arrives and leaves with it: a
        # scale for a map that is not being drawn is a field that can only confuse.
        self.window.set_heat_range_visible(self.model.heatmap_enabled)

        if self.model.heatmap_enabled:
            top = self.model.world.max_visit_count
            self.window.set_status(
                "Heat map on: a cell is coloured by how many times an ant has stood on "
                f"it through range(x) = {self.model.heat_range.expression} -- coldest at "
                f"one visit, hottest at the busiest cell so far ({top} "
                f"visit{'s' if top != 1 else ''})."
            )
        else:
            self.window.set_status(
                "Heat map off: cells are coloured by the state they hold now."
            )

    def on_heat_range(self, expression: str) -> None:
        """Recolour the heat map by a range function the user just typed.

        Accepted, the model's setter emits ``COLORS_CHANGED`` and ``_on_notification``
        does the rest -- full repaint against the new arithmetic, legend rewritten.
        The handler's own work is what happens around that.

        Rejected, the text stays in the field, exactly as a rejected rule string stays
        in the rule box: it is what the user needs in order to fix the typo, and the
        legend already names the range actually in force. What is *not* done is a
        repaint -- the canvas is still right, which is the difference between an error
        here and a reset there.
        """
        try:
            changed = self.model.set_heat_range(expression)
        except HeatRangeError as error:
            self.window.set_status(f"Rejected: {error}")
            return

        # Only a range the controller itself installed rewrites the field, and then
        # to the canonical spelling -- ``x^2`` becomes ``x ** 2``, stray spaces go --
        # so the characters on screen are the arithmetic on the canvas.
        live = self.model.heat_range.expression
        self.window.set_heat_range_expression(live)
        if not changed:
            self.window.set_status(f"Heat range is already range(x) = {live}.")
            return

        top = self.model.world.max_visit_count
        self.window.set_status(
            f"Heat range set to range(x) = {live}: visit counts are spread across the "
            f"ramp by that function, coldest at one visit and hottest at the busiest "
            f"cell so far ({top} visit{'s' if top != 1 else ''})."
        )

    def _apply_zoom(self, zoom: float) -> None:
        self.window.set_zoom_display(zoom)

    # ------------------------------------------------------------- model -> UI
    def _tick(self) -> None:
        if self.model.ant_count == 0:
            self.timer.stop()
            self.window.set_running(False)
            return
        self._run_steps(self.steps_per_tick)

    def _run_steps(self, count: int) -> None:
        """Advance *count* ant ticks, then bring the view up to date once.

        ``TICKED`` goes out on *every ant tick*, so a Steps-per-tick of 100 used
        to mean a hundred full view refreshes per frame -- canvas diff, marker
        rebuild and Stats panel, ninety nine times over. None of it is visible:
        the canvas, the markers and the panel all describe the world as it stands
        when the frame is drawn, not its history. The change journal accumulates
        across the batch, so the single pass at the end still paints every cell
        that moved.
        """
        self._batch_depth += 1
        try:
            self.model.step(count)
        finally:
            self._batch_depth -= 1
        if self._batch_depth == 0 and self._batch_pending:
            self._batch_pending = False
            self._sync_view()

    def _sync_view(self) -> None:
        """Everything a tick changes: the canvas, the markers, the numbers."""
        self._repaint_changed_cells()
        self._sync_markers()
        self._sync_stats()

    # ---- painting ---------------------------------------------------------
    def _rebuild_palette(self) -> None:
        """State colours for the current ruleset length, overrides included.

        State 0 is blank, so a ruleset of n states needs n-1 colours. Recolouring
        is display-only, which is why this is reachable from COLORS_CHANGED
        without any world reset.

        The colours come from the model, which is where the overrides a user
        picks are kept; this method only caches them for the per-cell repaints.
        LangtonAntModel.reset() empties the ruleset, and a RULES_CHANGED
        notification goes out before the preset installs the new one, so an
        empty ruleset is a state this has to survive.
        """
        self._palette = self.model.color_palette()

    def _color_for(self, state: int) -> str:
        if state <= 0:
            return ""
        if not self._palette:
            self._rebuild_palette()
        # A state can only exceed the palette if the ruleset changed without a
        # clear, which set_rules prevents; clamp rather than crash so a display
        # bug never kills a running simulation.
        return self._palette[min(state, len(self._palette)) - 1]

    def _sync_heat_scale(self) -> bool:
        """Bring the heat ramp round to the run: its top end, and its range function.

        The scale *is* the run: ``World.max_visit_count`` is kept per step, in the same
        call that counts the visit, so reading it costs nothing and the ramp cannot be
        left dividing by a number the pattern walked away from. The design this
        replaces pinned the top a margin above the maximum as of the last full repaint,
        to spare the incremental pass a second look at every cell -- and that is
        exactly what made a heat map look wrong while it was running: a cell's colour
        kept standing for a fraction of a visit count the run had already left behind.

        The range function is watched in the same breath because it rescales the canvas
        in exactly the same way: ``x`` to ``log(x)`` changes the arithmetic behind every
        count's colour, not just the one the ant stepped on. Comparing spellings rather
        than callables is what makes the check free, and the model has already compiled
        the text once, so nothing here can raise.

        Returns whether either moved, which is what tells the repaint path that *other*
        cells are now wearing the wrong colour too: shifting either end of the ramp
        rescales the whole canvas, not only the handful the ant just stepped on.
        """
        changed = False
        top = self.model.world.max_visit_count
        if top != self._heat_scale:
            self._heat_scale = top
            changed = True
        expression = self.model.heat_range.expression
        if expression != self._heat_range_expression:
            self._heat_range_expression = expression
            # The identity range needs no call: palette's own linear branch is that
            # arithmetic, already written, and it runs once per count rather than
            # once per cell. Any other spelling is the model's compiled function.
            self._heat_transform = (
                None if expression == DEFAULT_HEAT_RANGE else self.model.heat_range.value
            )
            changed = True
        if changed:
            self._heat_colors.clear()
        return changed

    def _cell_colour(self, cell) -> str:
        """The colour to draw a cell with, or ``""`` when it should not be drawn.

        ``""`` is the one answer both colourings agree on, and the canvas reads it the
        same way either time: state 0 is the canvas showing through, and a cell no ant
        has ever stepped on is not on the heat ramp either.

        The heat half reads through ``_heat_colors``, which caches a count's colour for
        as long as the scale and the range function hold still: a rescale asks the same
        question once per cell, and only those two can make the answer differ.
        """
        if not self.model.heatmap_enabled:
            return self._color_for(cell.state)
        colour = self._heat_colors.get(cell.visit_count)
        if colour is None:
            colour = heat_color(cell.visit_count, self._heat_scale, self._heat_transform)
            self._heat_colors[cell.visit_count] = colour
        return colour

    def _repaint_changed_cells(self) -> None:
        """Repaint the cells the model reports as changed, and nothing else.

        The journal is the whole point. ``World.step_cell`` already knows which
        cell it moved on, and the diff this used to be -- rebuild a dict of every
        touched cell, walk it, and compare -- ran on *every ant tick*, so a frame
        cost more the longer the run had gone: at 100 steps per tick and a few
        thousand cells the canvas was revisiting hundreds of thousands of entries
        per frame, which is what capped the tick rate. Positions already showing the
        colour they now call for are skipped, and a cell with nothing to show is
        removed: a blank cell is the canvas showing through, not a painted one.

        Heat-map mode runs the same loop on the same journal, because the journal
        holds every cell an ant touched -- which is exactly the set of cells whose
        visit count moved. What it adds is the guard in front of the loop: a run that
        has just found a busier cell has also moved the top of the scale, and every
        cell already on screen is measured against it. That is the one case worth a
        pass over the whole pattern, and :meth:`_rescale_heat_map` keeps it cheap by
        painting only the cells whose colour the new scale actually changes.
        """
        world = self.model.world
        if self.model.heatmap_enabled and self._sync_heat_scale():
            self._rescale_heat_map()
            return

        for pos in world.take_dirty():
            cell = world.peek_cell(pos[0], pos[1])
            self._paint_at(pos, cell)

        self._fit_if_bounds_changed()

    def _rescale_heat_map(self) -> None:
        """Recolour the pattern against the ramp's new top end.

        Reached only from heat-map mode, and only when the busiest cell has moved
        since the last look, which in a busy run is most frames. It walks every
        touched cell -- but a walk that reads a cached ramp and calls the view only
        where the colour differs is a fraction of what it sounds like: the cells at
        the bottom of a long scale usually keep the colour they had, and no cell is
        ever left measured against the top the run has outgrown.
        """
        world = self.model.world
        for cell in world.touched_cells:
            self._paint_at((cell.pos_x, cell.pos_y), cell)
        # The journal went through the same cells this pass just painted, so it is
        # drained rather than left for an incremental pass to answer twice.
        world.take_dirty()

        self._fit_if_bounds_changed()

    def _paint_at(self, pos: tuple[int, int], cell) -> None:
        """Bring one canvas cell round to the colour its reading now stands for.

        The single place a colour decision becomes a call on the view, so the
        incremental pass and a rescale cannot disagree about what counts as a change.
        The comparison is against the colour last drawn here, not against the state or
        the visit count behind it: two readings that paint the same colour are the same
        picture, and a cell with nothing to show is removed rather than painted.
        """
        colour = self._cell_colour(cell) if cell is not None else ""
        if colour == "":
            if pos in self._painted:
                self.window.grid_view.clear_cell(pos[0], pos[1])
                del self._painted[pos]
            return
        if self._painted.get(pos) == colour:
            return
        self.window.grid_view.paint_cell(pos[0], pos[1], colour)
        self._painted[pos] = colour

    def _repaint_all_cells(self) -> None:
        """Full redraw, after a preset, a colour change or a heat-map switch.

        A colour change moves no cell's state, so the journal has nothing to say
        about it -- which is why this path reads the world instead of the journal,
        and drains the journal on the way through so a later incremental pass
        cannot skip a cell this one already decided the colour of.

        It also reads the heat scale afresh, for the same reason: this is the one pass
        that is already looking at every touched cell, and a canvas about to be painted
        from scratch should be painted against the run as it stands at that moment.
        """
        self._sync_heat_scale()
        self.window.grid_view.clear_all()
        self._painted.clear()
        world = self.model.world
        for cell in world.touched_cells:
            colour = self._cell_colour(cell)
            if colour == "":
                continue
            pos = (cell.pos_x, cell.pos_y)
            self.window.grid_view.paint_cell(pos[0], pos[1], colour)
            self._painted[pos] = colour
        world.take_dirty()

        self._last_bounds = None
        self._fit_if_bounds_changed()

    def _fit_if_bounds_changed(self) -> None:
        """Fit the camera only when the pattern actually grew.

        ``setSceneRect`` to the rectangle already in force still churns the
        scrollbars and invalidates the viewport, and bounds only move when a cell
        is touched outside them -- so comparing against the last fitted bounds is
        the entire diff.
        """
        bounds = self.model.world.bounds
        if bounds == self._last_bounds:
            return
        self._last_bounds = bounds
        if bounds is not None:
            self.window.grid_view.fit_to_bounds(bounds)

    def _sync_canvas_colour(self) -> None:
        """Paint the canvas with the model's blank colour.

        State 0 has no cell items, so the canvas brush *is* the state-0 colour --
        the one colour in the legend that is not a cell fill. The model owns it for
        the same reason it owns the state overrides: a picked canvas colour has to
        outlive Clear and a preset reload.
        """
        self.window.grid_view.set_background_color(self.model.blank_color())

    def _sync_markers(self) -> None:
        """Ant positions as arrows, one per ant, coloured from the model.

        ``model.ant_color(slot)`` rather than the palette helper directly, so a
        colour picked for a roster position shows up here -- and so this row and
        the legend's ant row cannot disagree, since both read the same call with
        the same index.
        """
        markers = [
            AntMarker(
                x=ant.pos_x,
                y=ant.pos_y,
                direction=ant.direction,
                color=self.model.ant_color(index),
            )
            for index, ant in enumerate(self.model.ants)
        ]
        self.window.grid_view.set_ant_markers(markers)

    # ---- panels -----------------------------------------------------------
    def _sync_stats(self) -> None:
        """Two vertical lists: the world's numbers, then one ant's.

        Lists rather than a table, because the left column is narrow: four
        stretched columns there truncated the headers *and* the cells, so the
        panel needed scrolling to read and still came out as fragments. The world
        section answers "what has this run done"; the ant section, keyed to the
        dropdown at the top of the panel, answers "what has this ant done".
        """
        self.window.set_step_display(self.model.step_count)

        # Keyed by ant_id rather than zipped against model.ants: the rows come
        # out sorted by id and the ant list is in insertion order, so zip would
        # work today, but it would silently mislabel rows the moment an ant can
        # be removed out of order.
        tallies = {
            ant_id: (total, by_symbol)
            for ant_id, total, by_symbol in self.model.stats.ant_rows()
        }

        self._selected_ant_id = self._resolve_selected_ant_id()
        self.window.set_ant_choices(
            [(ant.label or f"ant {ant.ant_id}", ant.ant_id) for ant in self.model.ants],
            self._selected_ant_id,
        )
        self.window.set_world_stats(self._world_stat_rows())
        self.window.set_ant_stats(self._ant_stat_rows(self._selected_ant_id, tallies))

    def _resolve_selected_ant_id(self) -> int | None:
        """The ant the Stats panel should describe, clamped to the live roster.

        Every way the roster changes has to be survivable: Clear (no ants left),
        a preset reload (all new ids), an ant-type switch (same ids, new ant
        objects). A selection that no longer names a live ant falls back to the
        first ant, which is also what the dropdown shows.
        """
        ids = [ant.ant_id for ant in self.model.ants]
        if not ids:
            self._selected_ant_id = None
        elif self._selected_ant_id not in ids:
            self._selected_ant_id = ids[0]
        return self._selected_ant_id

    def _world_stat_rows(self) -> list[tuple[str, str]]:
        """The run's totals, then where the cells stand right now."""
        stats = self.model.stats
        world = self.model.world
        rows = [
            ("Steps", str(stats.step)),
            ("Visited cells", str(world.touched_count)),
            ("Painted cells", str(world.painted_count)),
            ("Busiest cell", f"{world.max_visit_count} visits"),
            ("Total moves", str(stats.total_moves)),
        ]
        rows += self._move_tally_rows(stats.moves_by_symbol)
        rows += self._state_tally_rows()
        return rows

    def _ant_stat_rows(
        self,
        ant_id: int | None,
        tallies: dict[int, tuple[int, dict[str, int]]],
    ) -> list[tuple[str, str]]:
        """Everything known about one ant, or why there is nothing to know."""
        ant = next((a for a in self.model.ants if a.ant_id == ant_id), None)
        if ant is None:
            return [("ants", "none placed")]

        total, by_symbol = tallies.get(ant.ant_id, (0, {}))
        placed = (
            "unknown"
            if ant.start_x is None or ant.start_y is None
            else f"{ant.start_x}, {ant.start_y}"
        )
        rows = [
            ("Position", f"{ant.pos_x}, {ant.pos_y}"),
            ("Facing", ant.direction_name),
            ("Placed at", placed),
            ("Moves", str(total)),
        ]
        rows += self._move_tally_rows(by_symbol)
        return rows

    def _move_tally_rows(self, counts: dict[str, int]) -> list[tuple[str, str]]:
        """Per-rule tallies in _RULE_SYMBOL_ORDER, for the rules in play only.

        A symbol the ruleset never mentions gets no row: an "L moves" line on an
        S-only ruleset would promise a rule the world does not have. The fixed
        order is also what keeps the rows from jumping around mid-run, which a
        Counter's first-seen key order would otherwise do.
        """
        in_play = {rule.symbol for rule in self.model.world.rules}
        return [
            (f"{symbol} moves", str(counts.get(symbol, 0)))
            for symbol in _RULE_SYMBOL_ORDER
            if symbol in in_play
        ]

    def _state_tally_rows(self) -> list[tuple[str, str]]:
        """How many touched cells sit in each state, blank included.

        Only states the run has actually reached, so a 2-state world does not
        spend five lines on zeros -- and the rows always add up to Visited cells.
        """
        counts = self.model.world.state_counts()
        return [(f"cells in state {state}", str(counts[state])) for state in sorted(counts)]

    def _sync_ant_type_combo(self) -> None:
        """The combo lists every visitor, since one World has one ant type."""
        entries = [(visitor_label(name), name) for name in ALL_VISITOR_NAMES]
        self.window.set_ant_types(entries, self.model.visitor_name)

    def _sync_facing_combo(self) -> None:
        self.window.set_facings(
            [(name.capitalize(), index) for index, name in enumerate(DIRECTION_NAMES)],
            current=0,
        )

    def _sync_static_panels(self) -> None:
        """Everything that follows from the ruleset + ant type: both rule
        boxes, the grammar hint, and the colour rows."""
        self._sync_rules_display()
        self._sync_colour_rows()

    def _sync_rules_display(self) -> None:
        """The read-only rule panels and the grammar hint.

        Split out from _sync_static_panels because a *rejected* rule string must
        refresh the read-only display (so it shows the ruleset still in force)
        without overwriting the user's bad input in the editable box.

        It deliberately never writes the editable box at all. A macro rule string
        has an expansion nobody typed: putting ``RLRLRL`` in the box in place of
        ``(RL)3`` would throw away the shorthand, and the next apply would then
        install a different (equivalent, but no longer obviously-the-same) string
        than the one being described. The box is written only where the
        controller itself replaced the ruleset -- see _sync_rule_input_box.
        """
        world = self.model.world
        rules = world.rules
        states = world.state_count
        grammar = grammar_for(self.model.visitor_name)

        if rules:
            flat = rules_to_string(rules)
            name = self.model.rule_name
            # Two spellings of one ruleset, shown side by side only when they
            # differ: the label the user typed, then the form the engine indexes.
            source = name if name == flat else f"{name} = {flat}"
            per_state = "  ".join(f"{state}:{rule.symbol}" for state, rule in enumerate(rules))
            cycle = f"each state lasts {states} visits before cycling to 0"
        else:
            source = "no ruleset loaded"
            per_state = ""
            cycle = ""

        self.window.set_rule_text(
            "\n".join(
                line
                for line in (
                    f"{self.model.visitor_name} on states 0..{states - 1}",
                    source,
                    per_state,
                    f"L=left  R=right  S=straight  U=u-turn  N=stay; {cycle}",
                    _MACRO_HINT,
                )
                if line
            )
        )
        self.window.set_grammar_hint(
            f"{visitor_label(self.model.visitor_name)} accepts "
            f"{grammar.describe_symbols()} ({grammar.describe_length()})."
        )

    def _sync_rule_input_box(self) -> None:
        """Show the live ruleset's own spelling in the editable box.

        Only for the paths where the controller, not the user, changed the
        ruleset: loading a preset, or falling back to a new ant type's default
        rules when the current string is illegal for it. Everywhere else what is
        in the box is the user's text, and it stays there.
        """
        self.window.set_rule_string(self.model.rule_name)

    def _sync_colour_rows(self) -> None:
        """What each colour on the canvas means, split into two labelled groups.

        The panel has exactly two jobs: name the colours a *cell* can be, and name
        the colours an *ant head* can be. Without the headers those two sets run
        together -- a row reading "ant 0" between "state 1" and "state 0 (blank)"
        invites you to read it as a state colour, and the ant rows are not states.

        Every row that carries a colour usually also offers to change it, and the
        ColorKey it carries is the controller's call rather than the view's: only
        this layer knows that "state 0 (blank)" colours the canvas rather than a
        cell, or that an ant row's colour belongs to a roster position. Headers
        print no colour, get no swatch, and so get no key -- which is the whole of
        the heat legend now: a gradient has no discrete colours to hand out, so its
        rows are the header naming the scale and the canvas row beneath it. See
        :meth:`_cell_colour_rows`.

                The palette is recomputed here instead of trusting the cached copy. The
        notification paths happen to refresh it first, but this method is also
        reachable directly (a future COLORS_CHANGED caller, a test), and guessing
        staleness from lengths is a trap -- the palette holds state_count-1
        colours, so any `len(self._palette) == state_count` check fails forever.
        It is a hue ramp over at most a dozen states; recomputing it is cheaper
        than being wrong.
        """
        self._rebuild_palette()

        rows: list[tuple[str, str, ColorKey | None]] = self._cell_colour_rows()

        ants = self.model.ants
        # The count goes in the header rather than becoming a row of its own. A
        # "none placed" row would need a colour for its swatch, and any colour
        # offered would read as an ant colour that does not exist.
        label = f"ant heads ({len(ants)})" if ants else "ant heads (none placed)"
        rows.append((label, "", None))
        for index, ant in enumerate(ants):
            # model.ant_color(index) is the marker's colour, so this row has to use
            # the same call with the same index or the legend lies about the canvas.
            # The key is the position, not the ant: the colour waits in the slot for
            # whoever stands there next, which is also how its default is chosen.
            rows.append((ant.label or f"ant {index}", self.model.ant_color(index),
                         ColorKey.ant(index)))
        self.window.set_color_rows(rows)
        # The legend is the panel that owns the colour affordances, so it is where
        # the reset button learns whether there is anything to undo.
        self.window.set_colors_customized(self.model.has_custom_colors())

    def _cell_colour_rows(self) -> list[tuple[str, str, ColorKey | None]]:
        """The rows that say what a *cell's* colour means -- the two ramps, apart.

        State colouring names one colour per state, and every one of those rows is
        pickable, because a state colour is an override the model keeps. Heat
        colouring has no states to name at all: the ramp runs over visit counts,
        and a legend still reading "state 1, state 2" above a canvas coloured by
        history would be describing a picture that is not on screen.
        """
        if self.model.heatmap_enabled:
            return self._heat_colour_rows()

        rows: list[tuple[str, str, ColorKey | None]] = [("cells", "", None)]
        # States 1..state_count-1 are the ones a cell can actually hold; 0 is
        # the background, listed last so the coloured ramp reads top-to-bottom in
        # the same order the ant cycles through them.
        for index, colour in enumerate(self._palette):
            rows.append((f"state {index + 1}", colour, ColorKey.state(index + 1)))
        rows.append(("state 0 (blank)", self.model.blank_color(), ColorKey.blank()))
        return rows

    def _heat_colour_rows(self) -> list[tuple[str, str, ColorKey | None]]:
        """The visit-count ramp, named but not spelled out.

        One header saying what the two ends of the scale stand for -- the coldest
        colour is one visit, the hottest the busiest cell in the run -- and the canvas
        row underneath it. No swatch rows. The ramp is a continuum, so a cell's colour
        comes from its own place on the scale rather than from a band the legend could
        name a range for, and any row would show one colour out of a gradient that has
        no count of colours in it. A sampled handful would be colours no particular
        cell on screen necessarily wears, which is the one thing a legend row must not
        be.

        The header quotes the live scale the canvas is painted with, so the panel can
        never name a span the run has left behind -- the mistake the pinned scale used
        to make, which is why the Stats panel no longer carries ramp rows of its own
        either. It quotes the range function too, because that is now half of what the
        two ends mean: ``1-57`` over ``x`` and over ``log(x)`` are two different maps,
        and a legend that named only the counts would describe neither. The blank row
        keeps its ``ColorKey``: a heat map recolours cells, not the canvas, and that row
        is still how the canvas colour gets picked.
        """
        top = self.model.world.max_visit_count
        through = f", range(x) = {self.model.heat_range.expression}"
        if top > 1:
            span = f"cells (visits: 1-{top}, coldest to hottest{through})"
        elif top == 1:
            span = f"cells (visits: 1 so far{through})"
        else:
            span = "cells (no visits yet)"
        rows: list[tuple[str, str, ColorKey | None]] = [(span, "", None)]
        rows.append(("state 0 (blank)", self.model.blank_color(), ColorKey.blank()))
        return rows

    # ---------------------------------------------------------------- lifecycle
    def shutdown(self) -> None:
        self.timer.stop()
        self.model.subject.clear_observers()
