# AGENTS.md — Ant Lab

Canonical briefing for AI agents and new contributors. `.clinerules` and
`.continue/rules/` point here; if a rule appears in more than one place, this
file is the source of truth.

## What this project is

**Ant Lab** — a Langton's Ant / turmite cellular-automata viewer. PyQt6 GUI,
MVC architecture, Visitor pattern for ant
turn rules, Subject/Observer for model→view notification. 828 tests.

- Runtime dependency: PyQt6 only. Python **3.10+** (uses `X | None`, `removesuffix`).
- Repo root: this folder (`Ant-Lab/`). All application code lives in **`src/`**.
- **License: GPL-3.0-or-later** (`LICENSE`). Anything added to the dependency
  list must be GPL-compatible; PyQt6 is dual-licensed GPL/commercial, so the
  free path is the one this repo takes. Do not vendor code whose license is not
  GPL-compatible, and new files should carry no license header beyond the
  project-wide grant described in `README.md` §11.

## Commands (exact — do not improvise)

The repo has a Nix flake. On NixOS / any Nix system this is the primary path:

```bash
nix develop          # dev shell: python w/ PyQt6+pytest+pytest-qt, ruff, Qt env vars
antlab               # shim: cd src && python app.py
antlab-test          # shim: cd src && QT_QPA_PLATFORM=offscreen pytest  (headless)
ruff check src       # lint (config in src/pyproject.toml: E F I W UP B SIM, line-length 100)
nix run .#           # launch GUI from committed working tree, no dev shell
```

Without Nix (conda/pip path, e.g. Windows):

```bash
pip install -r requirements-dev.txt
cd src
python -m pytest        # 828 tests, ~3s
python app.py           # opens the window
```

**`python app.py` and `pytest` must run with `src/` as the working directory**
(or `python -m pytest src/tests` from the repo root, which also works because
pytest finds `src/pyproject.toml`). A bare `pytest` from the repo root reads the
legacy root `pyproject.toml` and fails with 11 `ModuleNotFoundError: No module
named 'model'` collection errors — that is expected, not a bug.

Headless smoke test: `QT_QPA_PLATFORM=offscreen python app.py`.

## THE FOUR LOAD-BEARING RULES

Violating any of these breaks the test suite on purpose — the guards are in
`src/tests/test_package_structure.py`, enforced by AST, not by convention.

1. **One-way dependency direction:** `view → controller → model`.
   | Layer | May import | May never |
   |---|---|---|
   | `model/` | `utility/`, stdlib | PyQt6, `view/`, `controller/` |
   | `view/` | PyQt6, other `view/` modules, Qt-free `utility/` helpers | `model/`, `controller/` |
   | `controller/` | anything | widget internals (`findChild`, layout poking) |
   | `utility/` | stdlib only | PyQt6 |

   (`view/ → utility/` is allowed only for pure Qt-free maths like
   `utility/hsv_wheel.py`; the point of the rule is that the logic stays testable
   without a display, so maths in `view/` would defeat it.)

2. **`model/` and `utility/` are Qt-free.** Tests for them run with no display,
   in milliseconds. The AST guard fails the suite if a `from PyQt6...` appears
   in either layer.

3. **`src/` is a source root, not a package.** There is deliberately **no
   `src/__init__.py`**, and every import is bare:
   ```python
   from model.world import World            # correct
   from view.main_window import MainWindow  # correct
   from src.model.world import World        # WRONG — banned; resolves as a
                                            # namespace package and splits the
                                            # codebase into two spellings
   ```
   Never add `__init__.py` at the `src/` level, never write `src.`-prefixed
   imports, never add a console-script entry point like `src.app:main` to the
   root `pyproject.toml`. `app.py` sits at the top of `src/` and is run as
   `python app.py` from inside it.

4. **pytest's rootdir must be `src/`.** The `qt_api = "pyqt6"` pin, `pythonpath
   = ["."]`, and `testpaths` live in `src/pyproject.toml`. PyQt6 *and* PySide6
   may both be installed; without the pin every widget test fails an
   `isinstance(..., QWidget)` check against the wrong binding. Never pass
   `--qt-api` yourself.

## Project map

```
Ant-Lab/
  src/                    <- all application code (source root; see rule 3)
    app.py                  bootstrap: build_app() + main(); only entry point
    pyproject.toml          THE active config: pytest/coverage/ruff/qt_api
    model/                  Qt-free core
      cell.py                 WorldCell: position, state, visit_count
      world.py                World: sparse dict[(x,y)]→WorldCell, ruleset, bounds,
                              touched/painted + per-state counts + the busiest
                              cell's visit count
      rules.py                exactly 5 shared Rule objects; L=-1 S=0 R=+1 U=+2 N=0
      rule_macro.py           macro grammar: groups + repeat counts → flat string
                              (`(RL)3` → `RLRLRL`); capped at 1000 states
      rule_parser.py          rule string → ruleset (expands, then validates);
                              raises RuleError
      heat_range.py           the heat map's range function: compiles the typed
                              `range(x) = ...` text through an AST whitelist (arithmetic,
                              `x`, number literals, named maths functions; no attributes,
                              subscripts, other names or builtins) → HeatRange; raises
                              HeatRangeError; a value it cannot produce is NaN, not a raise
      ants.py                 AntHead + Normal/Color/Straight/UTurn; accept()
      visitors.py             4 visitors × 4 ant types; 12 invalid pairs raise
                              IncompatibleAntTypeError (the pattern enforces design)
      stats.py                SimStats: per-ant, per-rule move counts
      langton_model.py        LangtonAntModel: world + ants + visitor + stats +
                              the per-state colour overrides a user picks + the
                              rule string's display name (`rule_name`)
      presets.py              16 presets; each note cites measured step counts
      README.md               model-layer design decisions (read before model work)
    view/                   PyQt6 widgets (grid_view, main_window, zoom_overlay,
                            color_picker)
    controller/             simulation_controller.py — owns the QTimer
    utility/                observer.py (Subject/Observer/Changed), palette.py
                            (state ramp + the live visit-count heat ramp),
                            hsv_wheel.py (Qt-free colour-wheel geometry),
                            color_keys.py (which swatch a legend row stands for),
                            heat ramp maths takes an optional range function
    tests/                  828 tests, 20 files; see test table in README §6c
  docs/diagrams/        PlantUML sources (layers, model, visitor, view,
                        controller, observer, ui, 3 sequences)
  docs/out/             the rendered PNGs (committed on purpose, small)
  README.md               full human-facing manual (setup, troubleshooting)
  pyproject.toml          LEGACY template — dead config, do not use for tests
  flake.nix               Nix dev shell (antlab, antlab-test) + `nix run .#`
```

## Testing conventions

- Run from `src/`: `python -m pytest`. Expect **828 passed**.
- Model/rules/parser/observer/structure tests import no Qt and are instant;
  only view tests need a `QApplication`/display (headless: `QT_QPA_PLATFORM=offscreen`).
- The `QTimer` never free-runs in tests — `controller.on_step()` is called
  directly. Never start the timer in a test.
- External oracle: `test_presets.py` pins the Langton highway period (104
  steps / 22 new cells per period) — that's what catches turn/heading-order
  regressions.
- View tests: click a widget, assert its intent signal fires **and** that the
  canvas did not change (views must never act on their own clicks).
- The toolbar and the three panels carry **no tooltips** (`setToolTip` is not
  called in `view/main_window.py`). A tooltip is a top-level window of Qt's own,
  and the legend and Stats rows are deleted and rebuilt under a still cursor, so
  on Windows the panels used to answer a resting mouse with a stack of pop-ups
  too quick to read. `test_main_window.py::TestNoPanelTooltips` pins both halves
  of that: nothing in the panels asks for one, and the zoom overlay and the
  colour picker — built once, never rebuilt — still have theirs.
- Stats rows **leave by hiding, not by dying** (`_StatRows._sync` in
  `view/main_window.py`). The label set flickers mid-run — `cells in state n`
  exists only for states some cell currently holds, most on a stay-rule (`N`)
  run — and the old teardown answered each flicker by `setParent(None)` +
  `deleteLater()` on widgets that were on screen, which in Qt means reparenting
  a *visible* widget: it hides it and shows it again, and with no parent the
  re-show is a top-level window. Pinned by `TestSetters`: dropped rows are
  invisible and out of the layout, returning rows are the same widgets, and no
  row is ever parentless.
- Adding a feature (README §9): model first (test-first) → view widget with
  `objectName` + intent signal + setter → controller wires signal→model→setter
  → exactly one end-to-end integration test.

## Domain conventions

- Directions: `0=up, 1=right, 2=down, 3=left`, clockwise, screen coords (up = −y).
- Rules: `L=-1, S=0, R=+1, U=+2` rotation offsets, plus `N` (stay: offset 0 and
  `moves=False`, so the cell increments and the ant does not advance — it is in
  the Color/Straight/UTurn grammars, never the Normal one); `len(rule_string)`
  **is** the state count; symbols are case-insensitive (`LR`, `lr` and `Lr` all
  parse to the same ruleset); whitespace ignored.
- **Two rule grammars, in one order.** `model/rule_macro.py` expands the macro
  grammar — `(...)` groups, nestable, with a following integer copying the whole
  preceding group or symbol: `(RL)3` → `RLRLRL`, `R5L` → `RRRRRL`, `((RR)2L)2` →
  `RRRRLRRRRL` — and only then does the ant type's `Grammar` check the flat
  result. A count is total copies and can't be 0; `()`, unbalanced parens, a
  stray digit and an expansion over `MAX_EXPANDED_RULE_LENGTH` (1000, checked
  while building) raise `RuleError`. The expander is grammar-blind, so a bad
  symbol is still the grammar's message. The **flat string is always the internal
  form**: `World.rules` and `LangtonAntModel.rule_string` never see parentheses.
  `rule_name` is a display label only — the typed spelling, whitespace-free and
  upper case (`((rr)2l)2` → `((RR)2L)2`) — and it survives Clear but is replaced
  with the ruleset and emptied by `reset()`.
- The editable rule box is the user's text: applying a rule string never rewrites
  it (not even to canonical case). `_sync_rules_display()` writes only the
  read-only panels; the box is set by `_sync_rule_input_box()`, which runs solely
  when the controller itself installed new rules — a preset load or an ant-type
  fallback.
- Left-turn-on-blank convention (mirrors common white→right literature); patterns
  identical up to reflection.
- Camera (zoom/pan) lives in the view only; the model never learns the viewport.
- Colour: `utility/palette.py` derives the state ramp from the ruleset's length,
  and a user's pick is an **override** on `LangtonAntModel`
  (`set_cell_color` / `cell_color` / `color_overrides` / `set_blank_color` /
  `blank_color` / `set_ant_color` / `ant_color` / `has_custom_colors` /
  `reset_color_overrides`). A state override survives Clear, preset loads and rule
  edits, and is dropped only when the state stops existing; the canvas (state 0)
  override is never pruned, and an ant override is keyed by roster position so it
  waits in the slot for the next ant. Emitting `COLORS_CHANGED` must never reset the
  world — only `RULES_CHANGED` may.
- Every colour row in the legend is pickable (states, the canvas, each ant head);
  only section headers are inert, because they print no colour and get no swatch.
  A press carries a `utility.color_keys.ColorKey` — `state:n` / `blank` / `ant:i` —
  never a bare int, since state 0, the blank canvas and ant slot 0 are all "zero".
- **Heat-map mode** colours cells by `WorldCell.visit_count` instead of by state.
  The mode lives on `LangtonAntModel` (`heatmap_enabled` / `set_heatmap_enabled`)
  and switching it emits `COLORS_CHANGED` — it must never reset the world, and it
  survives Clear, presets and rule edits like the colour overrides do. The ramp is
  the other half of `utility/palette.py` (`heat_intensity` / `heat_ramp_color` /
  `heat_color`): one **continuous** hue interpolation, linear in visits, from one
  visit (coldest) to the run's busiest cell (hottest). Its top end is the live
  `World.max_visit_count` — `World.step_cell` keeps that per step, so no frame scans
  the cell dict — and it is never a margin pinned above an older maximum: that was
  the old design, and a cell's colour kept standing for a fraction of a count the run
  had already left behind. The controller (`_sync_heat_scale` / `_rescale_heat_map`)
  walks the whole pattern only on a frame where that maximum moved, and paints only
  the cells whose colour changed: `_heat_colors` caches a count's colour while the
  scale holds still, and `_painted` is keyed by the colour last drawn, not by the
  number behind it. There are no bands any more — `heat_stops`, `set_heat_stops`,
  `heat_band`, `heat_bands`, `heat_stop_counts`, `heat_reach` and `HEAT_MARGIN` are
  retired, and the Colors panel's "colours in the ramp" box with them. Heat mode
  paints every visited cell, including those sitting in state 0, so it goes through
  `GridView.paint_cell` (state-blind) rather than `set_cell`; the heat legend is one
  header naming the span (`cells (visits: 1-57, coldest to hottest, range(x) = x)`) plus
  the pickable canvas row — a gradient has no colours to hand out — and the Stats panel
  has no ramp rows of its own, only `Busiest cell`.
- **The heat map's `range(x) = __` field** says what a visit count *means*: the typed
  expression is applied to every count before it is placed on the ramp, so `x` is linear,
  `log(x)` separates a spiral's halving rings, `sqrt(x)` lifts the quiet cells. Compiled by
  `model/heat_range.py` through an AST whitelist — arithmetic, comparisons, a ternary, the
  name `x` (either case), number literals, and `sqrt, pow, exp, log, log2, log10, abs, min,
  max, floor, ceil, sin, cos, tan`; attributes, subscripts, other names and every builtin are
  refused, so typed text cannot run code. `^` reads as `**`; `HeatRange.expression` is the
  canonical spelling and is what both the field and the legend show. `LangtonAntModel.set_heat_range`
  raises `HeatRangeError` and keeps the previous function, exactly like a rejected rule string —
  and the field is *not* rewritten on rejection, because the typo is what the user has to fix.
  A formula's ends never move the ramp's ends (1 visit cold, busiest cell hot), and a value it
  cannot produce is NaN, which the palette puts at the cold end rather than raising mid-repaint;
  the model probes the counts the run currently holds and refuses a formula with a hole among
  them. Changing the range is `COLORS_CHANGED` and drops the `_heat_colors` cache like a moved
  maximum does; the field appears only while the heat map is on.
- Sparse grid: no width/height anywhere in the model.
- Stats panel shape: the controller writes `(label, value)` pairs and the view
  only lays them out — `set_world_stats` / `set_ant_stats` / `set_ant_choices`.
  Two vertical label/value lists (world, then the ant picked by the
  `antSelectCombo` dropdown) inside a scroll area, never a table: the left column
  is too narrow for columns that stay un-truncated. Rule tallies list in
  `_RULE_SYMBOL_ORDER` so rows never reshuffle mid-run.

## History & gotchas (why things look weird)

- **Root `pyproject.toml` is a dead template.** App config is `src/pyproject.toml`.
- **`src` was once a *retired* package name**: the GUI used to live in a separate
  `src` package with `src.models.*` imports; that was merged into the repo root and
  banned by guard tests. The folder name stayed, but **not** the package
  convention — rule 3 still bans root-prefixed imports.
- `checklists.txt` (the author's working checklist), `PLAN.md` (a dated plan for
  one shipped feature) and the old `design docs/` tree are gone; the architecture
  lives in `docs/diagrams/`, the prose in `README.md` §7, and the feature loop a
  plan would record in `README.md` §9. Nothing has to be cross-checked against a
  mock-up or a phase list that no longer matches the window.
- **Plan notes stay local.** `PLAN.md` is git-ignored on purpose: a working plan
  is scaffolding, and its value is the loop in §9, not the transcript.

## Where to look for more

- Human manual + troubleshooting: `README.md` (esp. §6b, §10).
- Model-layer decisions: `src/model/README.md`.
- Diagrams: `docs/README.md` (index), `docs/diagrams/` (`.puml` sources),
  `docs/out/` (rendered PNGs). Regenerate with `nix run .#diagrams` from the
  repo root (the output path must be absolute — see `docs/README.md`).

