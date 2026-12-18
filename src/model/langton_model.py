"""The root world model: owns the world, the ants, the active visitor, stats.

Ants live here and cells/ruleset live on World. The
active visitor lives here too: one owner was chosen so there is no chance of two
of them disagreeing about which ruleset is in force.

One Subject with a Changed payload replaces the three separate subjects an
earlier design showed. The payload enum carries the same information -- notably that
COLORS_CHANGED must not reset the world while RULES_CHANGED must -- without
views having to register with several objects.

The state colours a cell can be asked for live here too, as overrides on top of
the ramp ``utility.palette`` derives from the ruleset's length. They are the
model's rather than the controller's because they outlive a Clear, a preset
reload and an edit of the rule box: state that volatile cannot be kept correct in
a view-adjacent object, and it changes the world not at all.
"""

from __future__ import annotations

from collections.abc import Sequence

from model.ants import AntHead, ant_type_for_name
from model.heat_range import DEFAULT_HEAT_RANGE, HeatRange, HeatRangeError, compile_heat_range
from model.rule_parser import parse_rule_string, rule_name_for, rules_to_string
from model.rules import (
    DEFAULT_RULE_STRINGS,
    Rule,
)
from model.stats import SimStats
from model.visitors import AntHeadVisitor, visitor_type_for_name
from model.world import World
from utility.observer import Changed, Subject
from utility.palette import (
    DEFAULT_BLANK_COLOR,
    state_palette,
)
from utility.palette import ant_color as default_ant_color

#: A ``#rrggbb`` string, as the picker writes it and the canvas reads it.
HexColor = str

#: The most visit counts a typed heat range is probed at before it is installed. The
#: cap exists because a stay-rule run's busiest cell can be in the millions: probing
#: every count is what catches a domain hole at one of them, and probing all of them
#: would make a keystroke cost a million function calls.
_HEAT_RANGE_PROBE: int = 256

#: An ant roster position, which is what an ant-head colour is keyed by.
AntSlot = int


def _normalize_hex(hex_color: str) -> str:
    """Validate and canonicalize a colour handed in from the view layer.

    The picker only ever produces ``#rrggbb`` (``utility.hsv_wheel.hsv_to_hex``),
    but ``set_cell_color`` is public, and a half-written colour stored in the
    model would surface as a canvas that quietly paints nothing. Checking the one
    string here costs six lines; a stale bad colour costs the whole run.
    """
    text = hex_color.strip().lower()
    if text.startswith("#"):
        text = text[1:]
    if len(text) != 6 or any(character not in "0123456789abcdef" for character in text):
        raise ValueError(f"not a #rrggbb colour: {hex_color!r}")
    return f"#{text}"


class LangtonAntModel:
    """Simulation state and the only code path that mutates it."""

    def __init__(self, visitor_name: str = "NormalAntHeadVisitor"):
        self._world = World()
        self._ants: list[AntHead] = []
        self._visitor_name: str = visitor_name
        self._visitor: AntHeadVisitor = visitor_type_for_name(visitor_name)(self._world)
        self._stats = SimStats()
        self._next_ant_id = 0
        self._subject = Subject()
        #: State index -> picked colour, on top of the derived ramp.
        self._color_overrides: dict[int, HexColor] = {}
        #: Canvas colour, on top of ``DEFAULT_BLANK_COLOR``.
        self._blank_color: HexColor | None = None
        #: Ant roster position -> picked marker colour, on top of the derived
        #: identity ramp. Keyed by position because that is what
        #: ``utility.palette.ant_color`` keys its default by, so a picked colour
        #: is waiting in the slot for the next ant placed there rather than
        #: travelling with an ant that has since been cleared away.
        self._ant_color_overrides: dict[AntSlot, HexColor] = {}

        #: Heat-map mode: cells coloured by how often they have been visited
        #: instead of by the state they hold right now. Owned here rather than by
        #: the canvas for the same reason the colour overrides are: it is a
        #: viewing decision that has to outlive a Clear, a preset reload and a
        #: rule edit, and a mode the model does not know about cannot be kept.
        #: It is display only -- like every colour decision in this class,
        #: switching it emits ``COLORS_CHANGED`` and never touches the world.
        self._heatmap: bool = False

        #: The heat map's range function: what a visit count means before it is
        #: placed on the ramp. Compiled once here and kept, because the typed text
        #: is validated exactly once (``set_heat_range``) and the ramp then runs it
        #: per cell, and because like the mode above it has to outlive a Clear, a
        #: preset reload and a rule edit. ``x`` -- the linear ramp -- is the default.
        self._heat_range: HeatRange = compile_heat_range(DEFAULT_HEAT_RANGE)

        #: The ruleset as whoever set it named it: whitespace-free and upper
        #: case, but not expanded -- ``(RL)3`` keeps that spelling here while
        #: ``rule_string`` reports ``RLRLRL``. A label for the panels and the
        #: status line; nothing in the simulation reads it.
        self._rule_name: str = ""

        self.set_rule_string(DEFAULT_RULE_STRINGS[visitor_name])

    # ---- observation ----------------------------------------------------
    @property
    def subject(self) -> Subject:
        return self._subject

    def register_tick_observer(self, call_back) -> None:
        """Named wrapper matching the LangtonAntModel diagram."""
        self._subject.register(call_back)

    # ---- accessors ------------------------------------------------------
    @property
    def world(self) -> World:
        return self._world

    @property
    def stats(self) -> SimStats:
        return self._stats

    @property
    def ants(self) -> list[AntHead]:
        """A copy, so views cannot mutate the live ant list."""
        return list(self._ants)

    @property
    def ant_count(self) -> int:
        return len(self._ants)

    @property
    def visitor(self) -> AntHeadVisitor:
        return self._visitor

    @property
    def visitor_name(self) -> str:
        return self._visitor_name

    @property
    def step_count(self) -> int:
        """Number of ticks run so far. Named step_count because step() is the verb."""
        return self._stats.step

    @property
    def rule_string(self) -> str:
        """The live ruleset rendered flat: one symbol per cell state, macro-free.

        This is the internal form, and the one ``World.rules`` indexes. A macro
        rule string is stored expanded on purpose -- ``(RL)3`` and ``RLRLRL`` are
        the same machine, and the flat spelling is the one that stays fast to
        look a state up in. The spelling the user typed is ``rule_name``.
        """
        return rules_to_string(self._world.rules)

    @property
    def rule_name(self) -> str:
        """How the live ruleset is labelled: as typed, upper case, unexpanded.

        ``(rl)3`` answers ``(RL)3`` while ``rule_string`` answers ``RLRLRL``.
        The two are equal for a flat rule string, which is every preset. It is a
        display label and nothing else: the panel and the status line name the
        ruleset with it, while the simulation only ever reads ``rule_string``.
        ``reset()`` leaves it empty, because then no ruleset is in force.
        """
        return self._rule_name

    # ---- rules ----------------------------------------------------------
    def set_rules(
        self, rules: Sequence[Rule], *, rule_name: str | None = None
    ) -> None:
        """Install a ruleset and reset the world.

        ``rule_name`` is the label to show for the ruleset; left to ``None`` it
        is the rendered flat string, which is the only honest name for a ruleset
        that did not come from someone typing it.

        Resetting is required, not incidental: len(rules) is the number of cell
        states, so existing cells can hold states the new ruleset has no rule
        for. This is the RULES_CHANGED path; colour changes never come here.
        """
        self._rule_name = rule_name if rule_name is not None else rules_to_string(rules)
        self._world.set_rules(rules)
        self._world.clear()
        self._stats.reset()
        # A state the new ruleset has no rule for cannot be painted, so its
        # colour goes with it. Everything the user picked for a state that still
        # exists survives here -- that is the whole point of keeping overrides
        # separate from the derived ramp.
        self._color_overrides = {
            state: color
            for state, color in self._color_overrides.items()
            if 1 <= state < len(rules)
        }
        for ant in self._ants:
            ant.reset_to_start()
            self._stats.ensure_ant(ant.ant_id)
        self._subject.update(Changed.RULES_CHANGED, step=0)

    def set_rule_string(self, text: str) -> None:
        """Parse and install a rule string for the current ant type.

        The macro grammar runs first, so ``(RL)3`` installs six states, and the
        ruleset is labelled with what was typed rather than with its expansion:
        ``rule_name`` is ``(RL)3``, ``rule_string`` is ``RLRLRL``. The label is
        only assigned once the string parses, because a rejected string must not
        relabel the ruleset that is still live.

        Raises:
            RuleError: invalid for the current ant type. The controller catches
                this to show a toast; the world is left untouched.
        """
        rules = parse_rule_string(text, self._visitor_name)
        self.set_rules(rules, rule_name=rule_name_for(text))

    # ---- colours --------------------------------------------------------
    def color_palette(self) -> tuple[HexColor, ...]:
        """One colour for each reachable non-zero state, overrides applied.

        Same shape as ``utility.palette.state_palette``: indexed by ``state - 1``,
        so its length is ``state_count - 1``. The ramp is recomputed rather than
        cached, which is what lets an override outlive a Clear or a preset reload
        for free -- there is no derived palette to invalidate, only the overrides
        to lay over it.

        An empty ruleset (the instant between ``reset()`` and the preset that
        follows it) has no states to colour, and ``state_palette`` rejects fewer
        than one state, so that case returns an empty ramp instead of raising
        inside an observer callback.
        """
        states = self._world.state_count
        if states < 1:
            return ()
        colors = list(state_palette(states))
        for state, color in self._color_overrides.items():
            if 1 <= state < states:
                colors[state - 1] = color
        return tuple(colors)

    def cell_color(self, state: int) -> HexColor:
        """The colour for one state, or ``""`` when it has none.

        State 0 answers ``""`` like any state the ruleset does not reach: a blank
        cell is not painted, it is the canvas showing through, and its colour is a
        separate question the canvas asks (``blank_color``) rather than one about
        states. ``""`` is also the answer the canvas reads as "clear this cell", so
        conflating the two would repaint every blank cell with a solid block.
        """
        if state <= 0:
            return ""
        colors = self.color_palette()
        if state > len(colors):
            return ""
        return colors[state - 1]

    def color_overrides(self) -> dict[int, HexColor]:
        """A copy of the picked state colours, so a view cannot write into the model."""
        return dict(self._color_overrides)

    def set_cell_color(self, state: int, hex_color: HexColor) -> bool:
        """Pick a colour for one state. The only writer of a state override.

        Returns ``False`` and notifies nothing when the state is not one a cell
        can hold -- notably state 0, whose colour belongs to the canvas and so has
        its own writer, :meth:`set_blank_color`. On success the notification is
        ``COLORS_CHANGED`` and nothing else: recolouring must never reset the
        world, which is the distinction the ``Changed`` enum exists to encode.

        Raises:
            ValueError: ``hex_color`` is not a ``#rrggbb`` string.
        """
        if not isinstance(state, int) or not 1 <= state < self._world.state_count:
            return False
        color = _normalize_hex(hex_color)

        self._color_overrides[state] = color
        self._subject.update(Changed.COLORS_CHANGED, step=self._stats.step)
        return True

    # -- the canvas itself ---------------------------------------------------
    def blank_color(self) -> HexColor:
        """What an unpainted cell looks like: the picked colour or the default."""
        return self._blank_color or DEFAULT_BLANK_COLOR

    def blank_override(self) -> HexColor | None:
        """The picked canvas colour, or ``None`` when it is still the default."""
        return self._blank_color

    def set_blank_color(self, hex_color: HexColor) -> bool:
        """Pick the colour of the canvas, i.e. of every state-0 cell.

        Always accepted, because a canvas always exists: unlike a state colour
        there is no ruleset that can make state 0 unreachable, which is also why
        a picked blank outlives every rule edit rather than being pruned with the
        states.

        Raises:
            ValueError: ``hex_color`` is not a ``#rrggbb`` string.
        """
        self._blank_color = _normalize_hex(hex_color)
        self._subject.update(Changed.COLORS_CHANGED, step=self._stats.step)
        return True

    # -- ant markers ---------------------------------------------------------
    def ant_color(self, slot: AntSlot) -> HexColor:
        """The marker colour for the ant at roster position *slot*.

        A picked colour wins; otherwise the identity ramp from
        ``utility.palette`` supplies it. Positional on purpose -- see the note on
        ``_ant_color_overrides`` -- so recolouring "ant head 0" recolours whoever
        is standing in slot 0 now, and whoever stands there after a Clear.
        """
        return self._ant_color_overrides.get(slot) or default_ant_color(slot)

    def ant_color_overrides(self) -> dict[AntSlot, HexColor]:
        """A copy of the picked ant colours, keyed by roster position."""
        return dict(self._ant_color_overrides)

    def set_ant_color(self, slot: AntSlot, hex_color: HexColor) -> bool:
        """Pick a marker colour for roster position *slot*.

        A slot with no ant in it yet is still a legal target: the row only exists
        while an ant does, and Clear has to be able to empty the roster without
        throwing away a colour the user chose. Only a negative index is refused.

        Raises:
            ValueError: ``hex_color`` is not a ``#rrggbb`` string.
        """
        if not isinstance(slot, int) or slot < 0:
            return False
        color = _normalize_hex(hex_color)

        self._ant_color_overrides[slot] = color
        self._subject.update(Changed.COLORS_CHANGED, step=self._stats.step)
        return True

    # -- customisation as a whole --------------------------------------------
    def has_custom_colors(self) -> bool:
        """Whether anything at all has been recoloured -- the reset button's state.

        Spans all three kinds: the panel's one reset affordance undoes every pick,
        so a button that lit up for state colours only would sit there disabled
        with a hand-painted canvas and ant heads to undo.
        """
        return bool(self._color_overrides or self._ant_color_overrides or self._blank_color)

    def reset_color_overrides(self) -> None:
        """Back to the derived colours, everywhere -- the legend's reset affordance.

        Notifies only when there was something to undo, so a button pressed on an
        uncustomized palette does not repaint the canvas for nothing.
        """
        if not self.has_custom_colors():
            return
        self._color_overrides.clear()
        self._ant_color_overrides.clear()
        self._blank_color = None
        self._subject.update(Changed.COLORS_CHANGED, step=self._stats.step)

    # ---- heat map -------------------------------------------------------
    @property
    def heatmap_enabled(self) -> bool:
        """Whether cells are coloured by visit count rather than by state."""
        return self._heatmap

    def set_heatmap_enabled(self, enabled: bool) -> bool:
        """Switch visit-count colouring on or off. True if that changed anything.

        The notification is ``COLORS_CHANGED`` and nothing else, exactly as for a
        picked colour: a heat map is the same world read a different way, so
        switching it must not reset the run any more than recolouring it may. The
        world's own history -- each cell's ``visit_count`` -- is what it reads, and
        that is already kept whether or not anything is looking at it.

        Turning it off is the same act in the other direction, which is why this
        is a setter rather than a toggle: the caller states the mode it wants, and
        a model already in that mode says so and notifies no one, so a checkbox
        dragged back to where it started cannot repaint the canvas for nothing.
        """
        wanted = bool(enabled)
        if wanted == self._heatmap:
            return False
        self._heatmap = wanted
        self._subject.update(Changed.COLORS_CHANGED, step=self._stats.step)
        return True

    @property
    def heat_range(self) -> HeatRange:
        """The compiled range function the heat ramp runs.

        The object carries its own typed spelling (``heat_range.expression``), which
        is what the Colors panel and the legend show -- so the characters on screen
        and the arithmetic on the canvas cannot drift apart.
        """
        return self._heat_range

    def set_heat_range(self, expression: str) -> bool:
        """Install ``range(x) = <expression>`` as the heat map's scale. Tell if changed.

        The text is compiled before anything is stored, so a range the ramp cannot
        run never becomes state: :class:`~model.heat_range.HeatRangeError` leaves the
        previous function in force, which is what lets the panel keep whatever was
        typed while the map goes on colouring itself.

        A compiled function is then asked for a value at the visit counts the run
        currently holds. That is what catches the arithmetic slips -- ``1 / (x - 8)``
        on a run whose busiest cell has 8 visits, ``log(x - 5)`` at 5 -- where the
        user is looking, instead of painting a canvas that is cold for reasons nobody
        can see. It is a check of the run as it stands, not a promise about the rest
        of it: a range the pattern later walks out of stays installed and paints the
        counts it cannot evaluate at the bottom of the ramp, because silently
        replacing a scale the user chose would be worse than a colour that tells them
        the function has stopped working.

        ``COLORS_CHANGED``, never a reset -- the same contract as the mode switch
        above and every picked colour. The expression also outlives Clear, presets
        and rule edits, exactly as the mode and the colour overrides do.
        """
        candidate = compile_heat_range(expression)
        probe = self._heat_range_probe()
        if not candidate.evaluates_over(probe):
            raise HeatRangeError(
                f"heat range '{candidate.expression}' has no value for a visit count "
                f"between 1 and {max(probe)} -- the map would go cold"
            )
        if candidate.expression == self._heat_range.expression:
            return False
        self._heat_range = candidate
        self._subject.update(Changed.COLORS_CHANGED, step=self._stats.step)
        return True

    def _heat_range_probe(self) -> tuple[int, ...]:
        """The visit counts a typed range is asked to survive before it is installed.

        Every count when the run is small enough to afford it -- a domain hole at
        exactly one count is the failure worth catching, and sampling endpoints alone
        misses it. Above that, a ladder across the range plus both ends: a stay-rule
        run can have a busiest cell in the millions, and a set-time check has no
        business walking that.
        """
        top = max(self._world.max_visit_count, 2)
        if top <= _HEAT_RANGE_PROBE:
            return tuple(range(1, top + 1))
        step = -(-top // _HEAT_RANGE_PROBE)
        counts = set(range(1, top + 1, step))
        counts.update((1, 2, top))
        return tuple(sorted(counts))

    # ---- ant type -------------------------------------------------------
    def set_visitor_type(self, visitor_name: str) -> None:
        """Switch the active ant type, converting existing ants in place.

        Converting (rather than dropping) the ants is what lets the user change
        ant type without losing their placements. Positions and direction are
        preserved; identity counters are kept so the stats panel's rows stay
        labelled consistently.
        """
        if visitor_name == self._visitor_name:
            return
        visitor_type = visitor_type_for_name(visitor_name)
        ant_type = ant_type_for_name(visitor_type.ANT_TYPE.__name__)

        converted: list[AntHead] = []
        for ant in self._ants:
            replacement = ant_type(pos_x=0, pos_y=0)
            replacement.copy_state_from(ant)
            converted.append(replacement)
        self._ants = converted

        self._visitor_name = visitor_name
        self._visitor = visitor_type(self._world)
        self._subject.update(Changed.ANTS_CHANGED, step=self._stats.step)

    # ---- ants -----------------------------------------------------------
    def add_ant(self, x: int, y: int, direction: int = 0) -> AntHead:
        """Place one ant of the current type.

        Raises:
            ValueError: x or y is not an int (guards a stray float from a UI
                spin box silently truncating).
        """
        if not isinstance(x, int) or not isinstance(y, int):
            raise ValueError(
                f"ant position must be integer grid coordinates, "
                f"got ({x!r}, {y!r})"
            )
        ant_type = ant_type_for_name(self._visitor.ANT_TYPE.__name__)
        ant = ant_type(pos_x=x, pos_y=y, direction=direction)
        ant.ant_id = self._next_ant_id
        ant.label = f"{type(ant).__name__} #{self._next_ant_id}"
        self._next_ant_id += 1

        self._ants.append(ant)
        self._stats.ensure_ant(ant.ant_id)
        self._subject.update(Changed.ANTS_CHANGED, step=self._stats.step)
        return ant

    def clear_ants(self) -> None:
        self._ants.clear()
        self._stats.reset()
        self._subject.update(Changed.ANTS_CHANGED, step=self._stats.step)

    def reset_ants(self) -> None:
        """Put every ant back at its placement position and wipe the cells.

        Keeps the ruleset, so this is the reset-ants action rather than
        reset-world.
        """
        for ant in self._ants:
            ant.reset_to_start()
        self._world.clear()
        self._stats.reset()
        for ant in self._ants:
            self._stats.ensure_ant(ant.ant_id)
        self._subject.update(Changed.ANTS_CHANGED, step=0)

    def reset(self) -> None:
        """Wipe cells, rules and ants. The reset-world action."""
        self._world.reset()
        self._ants.clear()
        self._stats.reset()
        # No ruleset is in force to have a name, and a stale one would be shown
        # in the panel as though it still were.
        self._rule_name = ""
        self._subject.update(Changed.RULES_CHANGED, step=0)

    # ---- the simulation -------------------------------------------------
    def tick(self) -> None:
        """Advance every ant exactly once.

        Ants are stepped in list order, and because they phase through each
        other and may share a cell, order does not change any ant's turn rule.
        It can change which ant's state change a shared cell reflects, which is
        the accepted cost of letting ants phase through each other.

        Raises:
            IncompatibleAntTypeError: an ant's type does not match the active
                visitor. Should be unreachable via set_visitor_type, so if it
                fires it is a bug worth seeing rather than swallowing.
        """
        for ant in self._ants:
            rule = ant.accept(self._visitor)
            self._stats.record(ant.ant_id, rule)
        self._stats.advance_step()
        self._subject.update(Changed.TICKED, step=self._stats.step)

    def step(self, count: int = 1) -> int:
        """Run count ticks. Returns the number actually run.

        count is clamped to >= 0 so a cleared or negative step-count spin box
        cannot advance the world backwards or error out mid-animation.
        """
        if count <= 0:
            return 0
        for _ in range(count):
            self.tick()
        return count

    def dispatch_ant_head_visitor(self, visitor: AntHeadVisitor, count: int) -> None:
        """Step with an explicit visitor, matching the diagram's signature.

        Only used by tests and tooling that want a visitor other than the
        active one. The stats path is skipped here because stats are keyed to
        the active visitor's ant type.
        """
        for _ in range(max(0, count)):
            for ant in self._ants:
                ant.accept(visitor)
