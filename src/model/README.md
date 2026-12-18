# Model layer (`src/model/`)

Cellular automata core for Langton's ant and three extensions, built with an
MVC architecture and the Visitor pattern. This package is Qt-free by design: it
imports nothing from PyQt6, so it tests headless in milliseconds, and
`tests/test_package_structure.py` fails the suite if a Qt import ever appears
here.

Status: **complete and live** — the whole model layer, rule parsing (flat
strings plus the `(RL)3` macro grammar), the colour overrides and the heat
map's `range(x)` compiler. The window, grid renderer and controls in `view/`
and `controller/` sit on top of it.

## Running

```powershell
cd src
python -m pytest          # 828 tests, ~9s
```

The model-layer tests named in the layout below import no Qt, need no display,
and run in milliseconds; the view and controller tests need PyQt6 (headless:
`QT_QPA_PLATFORM=offscreen`).

`./src` is the source root, so imports are bare (`from model.world import World`).
`pyproject.toml` sets `pythonpath = ["."]` so pytest resolves them from anywhere.

## Layout

```
src/
  model/            Qt-free by design
    cell.py           WorldCell: position, state, visit_count
    world.py          World: sparse cells + ruleset, bounds, touched/painted/state counts,
                      the busiest cell's visit count
    rules.py          4 shared Rule objects, per-ant Grammars, RuleError
    rule_macro.py     macro grammar: groups + repeat counts -> flat rule string
    rule_parser.py    rule string -> ruleset (expands, then validates), raises RuleError
    heat_range.py     the heat map's range(x) text -> HeatRange (AST whitelist),
                      raises HeatRangeError; missing values come back as NaN
    ants.py           AntHead + Normal/Color/Straight/UTurn, accept()
    visitors.py       AntHeadVisitor + 4 concrete visitors
    stats.py          SimStats: per-ant, per-rule move counts
    langton_model.py  LangtonAntModel: owns world, ants, visitor, stats
  utility/
    observer.py       Subject / Observer / Changed enum
    palette.py        state ramp + the banded visit-count heat ramp (Qt-free)
  tests/
```

## The Visitor pattern

`AntHead.accept(visitor)` dispatches to `visitor.visit_<AntType>()`. There are
4 visitors x 4 ant types = 16 combinations; only 4 are valid. **The 12 invalid
combinations raise `IncompatibleAntTypeError`** rather than silently doing
nothing, so the pattern itself enforces the design constraint that, e.g., a
u-turn rule cannot be applied to a ColorAnt.

## Key design decisions

| Decision | Reasoning |
|---|---|
| Ants live on `LangtonAntModel`; cells + ruleset on `World` | Two owners for the ruleset were on the table; one owner removes the chance of them disagreeing. The model is the thin facade over world + ants + visitor. |
| Exactly 5 `Rule` objects, referenced by `world.ruleset[state]` | No duplicate Rule instances to keep in sync when rules change. |
| `Rule.offset` int, not a lambda | Direction is `0..3`; a turn is `(direction + offset) % 4`. Trivially testable. |
| Visitors hold no rules | One place to update the ruleset; a swapped ruleset takes effect at once. |
| `len(rule_string)` **is** the state count | Unbounded states. Changing rules must reset the world because existing cells may hold states the new ruleset has no rule for. |
| Sparse cells (`dict[(x,y)] -> WorldCell`) | The grid is unbounded; no width/height in the model at all. |
| One `Subject` + `Changed` enum, not three subjects | Carries the same information — notably `COLORS_CHANGED` must not reset while `RULES_CHANGED` must — without views registering with several objects. |
| Validation on commit, raising `RuleError` | A `QValidator` is character-level only and cannot express "at least 2 states" or "S is invalid for ColorAnt". The controller catches it to show a toast. |
| The macro grammar is a separate expander, in front of the parser | `rule_macro.expand()` turns `(RL)3` into `RLRLRL` and never judges a symbol; `Grammar` judges the flat string and never sees a parenthesis. One layer expands, one validates, so a rejection always names which of the two was broken -- and `World.rules` stays a plain list indexed by state, because the shorthand is expanded once, on commit, and costs nothing per tick. |
| A ruleset carries a name *and* a form | `LangtonAntModel.rule_name` is the typed spelling (`((RR)2L)2`), `rule_string` the flat expansion (`RRRRLRRRRL`). Only the label can tell the user what is in their own rule box, and only the flat form can be indexed by state, so both are kept rather than making a panel contradict the editor. `set_rules` derives the label from the rules when there is no typed spelling to remember, and `set_rule_string` assigns it only after a successful parse -- a rejected string must not relabel the live ruleset. |
| Expansion is capped *during* the walk, at 1000 states | `((((R9)9)9)9)` is 9^9 states and a 60-digit count is worse. A cap measured after the string exists is an out-of-memory bug, so the running total is checked before each append, using big-int arithmetic so an absurd count is refused without ever allocating. |
| Camera (zoom/pan) lives in the view only | The model never learns about the viewport. |
| Every cell keeps a `visit_count`, whether or not anything is reading it | The history is what a heat map paints, and a count that only started being kept when the heat map was switched on would show a blank canvas for the run it was asked to explain. `World.step_cell` increments it and maintains `max_visit_count` alongside it, per step, for the same reason `_bounds` and the change journal exist: the answer has to be free at repaint time. |
| The heat map's colour scale is the **live** maximum, not a pinned one | `utility.palette.heat_color` interpolates hue linearly, in visits, between one visit and `World.max_visit_count` -- which `step_cell` keeps per step, beside the visit it just counted -- so reading the top of the ramp costs nothing and the map can never be measured against a count the run has walked past. Repainting follows that rule: the controller walks the whole pattern only on a frame where the maximum moved, and paints only the cells whose colour the new scale changes (a ramp cache keyed by visit count, and a diff against the colour last drawn). A visit count one step away from its neighbour paints a near-identical colour, which is the gradient the map is for; the banded version this replaced hid it behind ranges. The mode itself (`heatmap_enabled`) is model state, like the colour overrides, because it has to survive Clear and a preset reload -- and switching it is `COLORS_CHANGED`, never `RULES_CHANGED`. |
| What a visit count *means* is the user's: `range(x) = ...` | A linear ramp is right about spacing and wrong about shape -- a spiral's traffic halves per ring, so half the pattern lands in colours no eye separates. `model/heat_range.py` compiles the typed text through an AST whitelist (arithmetic, comparisons and a ternary, the name `x`, number literals, and named maths functions; attributes, subscripts, other names and every builtin are refused), so a bad formula is answered with a sentence instead of run, and `LangtonAntModel.set_heat_range` installs only what compiles. Two invariants make the result readable: the ramp's **ends stay anchored** (one visit cold, the busiest cell hot -- a range function rescales spacing, not which cell is hottest), and a **missing value is NaN rather than a raise**, so `1 / (x - 5)` cools that cell instead of killing a repaint. The model probes the counts the run currently holds and refuses a formula with a hole among them -- where the user is looking -- and does not police the rest of the run, because replacing a chosen scale mid-flight is worse than one cold cell. |
| State colours stay derived, and a user's pick is an **override** on `LangtonAntModel` | `utility/palette.py` invents a ramp from `len(ruleset)`; `set_cell_color` lays a picked hex over it. Recomputing the ramp per call (never caching it) is what lets an override survive Clear, a preset reload and a rule edit for free. An override is dropped exactly when its state stops existing. Hex strings live here, and the *derivation* lives in `utility`, so the model keeps no palette to go stale. |
| The canvas (state 0) and the ant markers have their own override stores, not entries in the state ramp | They are not state colours. A blank cell has no fill at all -- state 0 is the canvas showing through -- so storing a picked blank in the ramp would either paint a solid block over every untouched cell or be silently ignored by the cell repaint path. Ant colours are keyed by **roster position**, because that is how `utility.palette.ant_color` chooses their default: the colour belongs to the slot, so it survives Clear and waits for whoever is placed there next. Three stores, and `has_custom_colors` / `reset_color_overrides` treat them as one. |

## Conventions

- **Directions**: `0=up, 1=right, 2=down, 3=left`, increasing clockwise.
  Screen coordinates, so up is `-y`.
- **The change journal**: `World.step_cell` records the position it moved on, and
  `World.take_dirty()` hands those positions to the renderer and empties the set.
  This is the model's only concession to drawing: without it the view has to diff
  every touched cell on every ant tick, so a tick costs more the longer the run
  has gone (measured at 271 ms per 100-step tick on a few thousand cells). It is
  a drain, not a peek -- there is deliberately no way to read the journal without
  clearing it, because a second reader would repaint stale cells. `clear()` drops
  it, since those positions belong to a world that no longer exists. It journals
  every cell `step_cell` *touched*, not only cells whose state ended up different,
  which is what the heat map leans on: in a one-state ruleset a cell's state never
  changes at all while its visit count moves on every tick.
- **Rules**: `L=-1, S=0, R=+1, U=+2` rotation offsets, plus `N` (stay): offset
  `0` and `moves=False`, so the cell's state still increments while the visitor
  skips `advance()`. `offset` alone cannot separate `N` from `S`, which is why
  the flag exists. `N` is offered to the Color, Straight and UTurn grammars but
  never to the Normal one -- the `GRAMMARS` table rejects it, so Langton's ant
  never sees a rule that would pin it to one cell.
- **Left on blank**: the convention here is the left/right ant turning *left* on
  a blank cell, which mirrors the more common white->right convention. Patterns
  are identical up to reflection.
- **Case-insensitive symbols**: `LR`, `lr` and `Lr` all parse; each symbol is
  canonicalised to upper case for the `RULE_BY_SYMBOL` lookup, so the five
  shared `Rule` instances stay unique. Whitespace is ignored,
  so a wrapped rule box can contain newlines.
- **Macro grammar first, then the ant type's grammar**: `(...)` groups nest, and
  an integer after a group or a symbol copies that whole term -- `(RL)3` is
  `RLRLRL`, `R5L` is `RRRRRL`, `((RR)2L)2` is `RRRRLRRRRL`. A count is the total
  number of copies and must be at least 1. Whitespace stays insignificant,
  *including between a term and its count*, so a line wrap can never strand a
  count from what it repeats. Case folding stays in the parser, never in the
  expander.

## Known accepted behaviour

Two ants sharing a cell are stepped in list order, so the second sees the state
the first just wrote and they can diverge. This is the accepted cost of letting
ants phase through each other, and is pinned by
`test_ants_may_share_a_cell_and_see_each_others_changes`.

A ruleset made only of stay rules (`"NN"`, `"NNN"`, ...) never moves its ant:
the simulation keeps ticking, the one cell under the ant cycles through every
state forever, and the bounds never grow. Nothing detects or refuses this -- a
Langton automaton that stops travelling is a legitimate result, not an error,
and the Stats panel's `Visited cells` row is where it shows up. Pinned by
`test_an_all_stay_ruleset_never_moves_the_ant`.
