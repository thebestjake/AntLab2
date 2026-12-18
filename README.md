# Ant Lab - Langton's Ant / Turmite Viewer

A PyQt6 cellular-automata viewer built on an MVC architecture with the Visitor
pattern: presets, transport (start / pause / stop / step), an ant placer, a
zoomable grid canvas, rule and colour panels (including a visit-count heat map
with a user-defined range function), live stats, and a Qt-free model layer
covered by 828 tests.

Other documents in this repo worth knowing about:

| Path | What it is |
|---|---|
| `docs/diagrams/`, `docs/out/` | The architecture as PlantUML (`.puml`) sources and their rendered PNGs - layering, per-layer class diagrams, the UI, and three sequence diagrams |
| `docs/README.md` | The diagram index: what each one is for, and how to re-render them |
| `src/model/README.md` | Model-layer design decisions and conventions |
| `AGENTS.md` | The canonical brief for an AI assistant or new contributor: commands, hard rules, gotchas |

Licensed GPL-3.0-or-later; see [LICENSE](LICENSE) and section 11.

---

## 1. Quick start

Everything you need, in order (PowerShell; Linux equivalents in section 4):

```powershell
conda create -n antlab python=3.11 -y
conda activate antlab
cd Ant-Lab
pip install -r requirements-dev.txt
cd src
python -m pytest        # 828 tests, ~3s - all should pass
python app.py           # opens the window
```

There is nothing to compile. Python is interpreted, so "build the project" means
"create an environment and install the dependencies." The two commands that
matter day to day are `python app.py` and `python -m pytest`, and **both must be
run from inside `src/`**.

On a **Nix-based system** (NixOS, or any Linux distro with Nix and flakes
enabled) there is no environment to create and nothing to pip-install: section
4d covers dependencies, running the app and running the tests with one
`nix develop`.

---

## 2. Project layout

```
Ant-Lab/
  src/            <- all application code lives here
    app.py              #  QApplication bootstrap + main(); the only entry point
    pyproject.toml      #  pytest / coverage / ruff config for the app
    model/              #  Qt-free: WorldCell, World, rules, rule_parser,
                        #  rule_macro (groups + repeat counts), heat_range
                        #  (the heat map's range(x) compiler),
                        #  AntHead + 4 subclasses, 4 visitors, stats, LangtonAntModel
    view/               #  PyQt6 widgets: grid_view.py, main_window.py,
                        #  zoom_overlay.py, color_picker.py (the floating HSV wheel)
    controller/         #  simulation_controller.py (owns the QTimer)
    utility/            #  observer.py (Subject/Observer/Changed), palette.py,
                        #  hsv_wheel.py (Qt-free hue-ring geometry + HSV maths),
                        #  color_keys.py (state / blank / ant swatch keys)
    tests/              #  828 tests across 20 files
  docs/diagrams/  # PlantUML sources: layering, model, visitor, view, controller,
                  #  observer, the UI, and three sequences
  docs/out/       # the rendered PNGs (committed on purpose - they are small, and
                  #  a reader should not have to run Java to see the design)
  requirements.txt      # runtime dependency (PyQt6)
  requirements-dev.txt  # runtime + test/lint dependencies  <- install this
  pyproject.toml        # repo-level metadata (legacy; see the note below)
  flake.nix             # Nix flake: dev shell + `ant-lab` launcher (see section 4d)
  flake.lock            # nixpkgs revision pinned by that flake
```

**`src/` is a source root, not a package.** There is deliberately no
`src/__init__.py`, so every import inside the app is bare:

```python
from model.world import World            # correct
from view.main_window import MainWindow  # correct
from src.model.world import World  # wrong - will not resolve
```

`src/pyproject.toml` sets `pythonpath = ["."]` so pytest can resolve those
imports. `tests/test_package_structure.py` pins which import spellings are legal,
so adding a top-level `__init__.py` fails the suite rather than breaking things
silently.

> **Note on the root `pyproject.toml`.** It is a leftover template; its
> `testpaths`/`pythonpath` entries are relative to the repo root and mean
> nothing there. It deliberately has no console-script entry point: `src/` is
> a source root, not an importable package, so a `src.app:main` style target
> can never work. Do not use the root file to run the tests - the config that
> matters is `src/pyproject.toml`. Section 6b explains why a bare `pytest`
> from the repo root errors.

---

## 3. Prerequisites

| Requirement | Version | Notes |
|---|---|---|
| Python | **3.10 or newer** | `src/pyproject.toml` declares `requires-python = ">=3.10"`; the code uses `X \| None` unions and `str.removesuffix`. |
| PyQt6 | 6.4 or newer | the only runtime dependency |
| pytest, pytest-qt, pytest-cov, pytest-mock, ruff | see `requirements-dev.txt` | test and lint tooling |
| conda (optional) | any recent | Miniconda or Anaconda |
| Nix (optional) | flakes enabled | replaces python/pip/conda entirely; see section 4d. Linux only. |
| X11 / OpenGL system libs (Linux only) | - | see section 4c; not needed under Nix, which supplies Qt itself |

If you have **PySide6 installed alongside PyQt6**, nothing needs to be done:
`qt_api = "pyqt6"` is pinned in `src/pyproject.toml`. Without that pin,
pytest-qt picks whichever binding it imports first, and every widget test then
fails an `isinstance` check against the other binding's `QWidget` - a failure
that looks like a bug in the view layer and is nothing of the sort. Never pass
`--qt-api` yourself.

---

## 4. Installing the dependencies

### 4a. Windows, with conda

Open **Anaconda Prompt** (or run `conda init powershell` once, then restart your
shell). `cd` to the directory holding this README:

```powershell
conda create -n antlab python=3.11 -y
conda activate antlab

cd Ant-Lab
pip install -r requirements-dev.txt
```

That single command installs PyQt6 plus pytest, pytest-qt, pytest-cov,
pytest-mock and ruff - `requirements-dev.txt` pulls in `requirements.txt` with a
`-r` line.

Verify the install:

```powershell
python -c "import sys, PyQt6.QtCore; print(sys.version); print(PyQt6.QtCore.QT_VERSION_STR)"
python -c "import sys; print(sys.executable)"
```

The first should print Python 3.10 or newer and a Qt version string. The second
should point inside `...envs\antlab\python.exe`; if it does not, you installed
into a different environment than the one you activated.

Prefer conda channels over pip for Qt? This works too:

```powershell
conda create -n antlab python=3.11 pyqt -c conda-forge -y
conda activate antlab
pip install -r requirements-dev.txt
```

When you are done: `conda deactivate`.

### 4b. Windows, with venv (no conda)

```powershell
cd Ant-Lab
python -m venv .venv
.\.venv\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
```

If PowerShell refuses to run `Activate.ps1`:

```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
```

From cmd.exe, activate with `.venv\Scripts\activate.bat` instead.

### 4c. Linux (Debian/Ubuntu; RPM note after)

PyQt6 wheels bundle the Qt libraries but still need the system's OpenGL, XCB and
fontconfig stack. Without them, `import PyQt6.QtWidgets` fails with
`libxcb-...so: cannot open shared object file`, or the app aborts at startup:

```bash
sudo apt-get update
sudo apt-get install -y \
    libgl1 libegl1 libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 \
    libxcb-keysyms1 libxcb-render-util0 libxcb-image0 libxcb-shape0 \
    libdbus-1-3 fontconfig
```

RHEL/Fedora equivalent:

```bash
sudo dnf install mesa-libGL libxcb libxkbcommon dbus-libs fontconfig
```

Then create the environment. With Miniconda or Anaconda:

```bash
conda create -n antlab python=3.11 -y
conda activate antlab
cd Ant-Lab
pip install -r requirements-dev.txt
```

With plain `venv` instead:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements-dev.txt
```

Or let conda-forge supply Qt:

```bash
conda create -n antlab python=3.11 pyqt -c conda-forge -y
conda activate antlab
pip install -r requirements-dev.txt   # the PyQt6 requirement is already satisfied
```

### 4d. Nix-based systems (NixOS, or any Linux distro with Nix)

The repo ships `flake.nix`, so there is no environment to create and nothing to
pip-install. One command drops you into a shell with Python, PyQt6, pytest,
pytest-qt, pytest-cov, pytest-mock and ruff - all fetched prebuilt from
cache.nixos.org - and exports the Qt platform-plugin paths (`QT_QPA_PLATFORM_PLUGIN_PATH`
et al.) that an unwrapped `python` importing PyQt6 otherwise lacks:

```bash
nix develop
```

Flakes must be enabled (`nix-settings.nix.flakes = true;` on NixOS, or
`experimental-features = nix-command flakes` in `~/.config/nix/nix.conf`). The
flake supports Linux only; nixpkgs' PyQt6 does not build on macOS.

Inside the shell the flake defines two shortcuts:

```bash
antlab                    # = cd src && python app.py
antlab-test               # = cd src && QT_QPA_PLATFORM=offscreen python -m pytest
antlab-test -k highway    # any pytest arguments pass through
```

Everything from sections 5 and 6 also works verbatim inside the shell - `python
app.py` from `src/`, `python -m pytest`, `ruff check .` - and
`antlab-test` runs the full suite headlessly (offscreen Qt platform, so no
display is needed).

Verify the install:

```bash
nix develop -c bash -c 'python -c "import sys, PyQt6.QtCore; print(sys.version); print(PyQt6.QtCore.QT_VERSION_STR)" && cd src && QT_QPA_PLATFORM=offscreen python -m pytest -q'
```

The first part prints Nix's Python (3.10+) and a Qt version string; the second
should end with all tests passing.

Without entering the shell, the flake also builds a launcher that runs the app
straight from the working tree (it carries a snapshot of your committed files,
so edit code then re-run to pick changes up):

```bash
nix run .#                # opens the Ant Lab window
nix shell .#              # alternative: puts `ant-lab` on $PATH
```

Three gotchas:

- Flakes only see files git knows about. If `nix develop`/`nix run` cannot find
  a file you just created, `git add` it (even `git add -N`, intent-to-add, is
  enough).
- The Qt libraries come from nixpkgs, not pip - do not `pip install PyQt6`
  inside the shell.
- `flake.lock` pins the nixpkgs revision; `nix flake update` bumps it. Commit
  both `flake.nix` and `flake.lock`.

---

## 5. Running the program

Always from **inside `src/`**, because that is the source root:

```powershell
cd Ant-Lab/src
python app.py
```

On Linux: `cd Ant-Lab/src && python app.py`.

On a Nix-based system, no environment setup is needed at all - `nix run .#`
from the repo root opens the window, or `nix develop` followed by `antlab`
(section 4d).

any IDE works, with one caveat: point its working directory and interpreter at
the environment you just built, and run from inside `src/` - an IDE that runs
`app.py` from the repo root will fail to resolve the bare `model` / `view`
imports, which is rule 3 in `AGENTS.md`, not a broken file.

The window ("Ant Lab - PyQt6 MVC") opens with the **Langton (LR)** preset
already loaded and the simulation stopped. The controls, matching the layout in
`docs/out/ui.png`:

| Control | Effect |
|---|---|
| **Presets** dropdown | Loads a named configuration: its visitor (ant type), its rule string, and its ant placements. Sixteen ship: `Langton (LR)`, `4-fold symmetric LR`, `Fisheye (RLR)`, `Fast spreader (RRL)`, `Slow box (RRLL)`, `Trivial loop (RRR)`, `Mirrored highway (RLRL)`, `Filled box (LRRRRRLLR)`, `Stay blob (LRN)`, `Stay trap (LLN)`, `Diagonal lane (LRS)`, `Straight box (LRSS)`, `Straight line (SRSS)`, `Stay lane (LRSN)`, `Bounded u-turn (LRU)`, `U-turn wander (LRSU)`. The status line shows the preset's note. |
| **Stop / Pause / Play / Step** | `Play` starts the `QTimer` (16 ms per tick); `Pause` and `Stop` stop it; `Step` advances one tick with the timer left off. |
| **Steps** spinner | How many model steps happen per timer tick, and per `Step` press. |
| **t=0** | The tick counter, kept in its own label so it is never confused with the Steps-per-tick spinner. |
| **AntType** dropdown | Switches the visitor: Normal, Color, Straight, UTurn. If the current rule string is illegal for the new type, the controller installs that type's default rules and says so in the status line. |
| **Rule** box + **apply** | Edits the ruleset. Validation happens on commit: a rejected string leaves the world untouched and the status line explains why. `L`=left, `R`=right, `S`=straight, `U`=u-turn, `N`=stay (the cell still advances one state, but the ant keeps both its heading and its cell), one character per cell state, so the string's length *is* the number of states. `N` is offered to every ant type except the Normal one, whose grammar is exactly two `L`/`R` rules. Symbols are case-insensitive (`LR`, `lr` and `Lr` all parse to the same ruleset); whitespace is ignored. **Groups and repeat counts** are accepted shorthand: `(RL)` is `RL`, `(RL)3` is `RLRLRL`, `R5L` is `RRRRRL`, and groups nest, so `((RR)2L)2` is `RRRRLRRRRL`. A count means that many copies in total, and it copies the whole preceding group; `()`, a `0` count, an unclosed group and an expansion past 1000 states are all refused. What runs is always the flat expansion, and the panel and status line name both spellings (`(RL)3 = RLRLRL (6 states)`), while the text you typed stays in the box untouched - the box is rewritten only when the controller changes the ruleset itself: loading a preset, or an ant type falling back to its default rules. Below it, a read-only panel shows the live ruleset, the grammar the current ant type accepts, and one line spelling out the group syntax. |
| **X / Y / Facing** + **add** | Adds an ant at a position with a heading. Facing is not cosmetic: four ants on one cell all facing up retrace one ant's path, whereas one ant facing each way produces the classic 4-fold Langton pattern. |
| **Stats panel** (left column) | An **Ant** dropdown above two vertical lists, one label and one value per line. Under `World`: `Steps`, `Visited cells` (cells ever touched), `Painted cells` (cells holding a non-blank state right now - what the canvas actually holds), `Busiest cell` (how many times the single most-visited cell has been stood on), `Total moves`, one `<symbol> moves` row for every rule the ruleset uses, and one `cells in state n` row for every state the run has reached. In heat-map mode that busiest-cell count is also where the colour ramp's hottest colour sits. Under `Selected ant`: that ant's `Position`, `Facing`, `Placed at`, `Moves`, then its own per-rule tallies. The dropdown decides which ant the second half describes; the choice survives ticks, preset reloads and ant-type switches, and falls back to the first ant when the selected one is gone (Clear leaves `ants: none placed`). Nothing is ever truncated: how many rows there are is the ruleset's decision, so the list scrolls vertically in a window too short to show it all. The panel used to be a four-column table, and inside the narrow left column that truncated both its headers and its cells. |
| **Clear** | Empties the canvas and removes all ants, keeping the current rules. |
| **^ / v** | Zoom in / out on the canvas, with the current zoom shown as a percentage. The model never learns about the viewport. |
| **Colors panel** | A legend for the canvas, in two labelled groups: under `cells`, one row per state a cell can actually hold (plus `state 0 (blank)`), and under `ant heads (n)`, one row per ant. An ant's swatch is its marker's colour on the canvas, so it is how you tell arrows apart. **Every swatch is clickable**: it opens a floating HSV colour wheel beside that row, and closing the wheel applies the colour -- Escape or `cancel` keeps the old one. So you can repaint any state, the canvas itself (state 0), or any ant head's marker. A picked colour survives Clear, a preset reload and editing the rule box; `reset colours` puts the derived ramp back everywhere at once, and is disabled when nothing has been customized. The panel fills the rest of its column under Rules, and scrolls only when the rows genuinely outnumber the room -- the ruleset and the user's ant count together decide how many rows there are. |
| **heat map (colour by visits)** checkbox, at the top of the Colors panel | Repaints the same run by history instead of by present state: every cell an ant has ever stood on is coloured from one ramp, interpolated between one visit (the coldest colour on the canvas) and the run's busiest cell (the hottest), so the gradient on screen is the run's own shape and the scale moves with it instead of lagging behind it. Two things it shows that state colouring cannot: cells that are holding state 0 *right now* but have been walked over many times (on `LR` every other visit returns a cell to 0, so about half the pattern is invisible in the normal view), and rulesets whose cells never leave state 0 at all, where the ordinary canvas stays blank however far the ant has been. The legend changes with it: the state rows give way to a header naming the span the gradient runs over - `cells (visits: 1-57, coldest to hottest, range(x) = x)` - and nothing else, because a gradient has no set of colours for the panel to list and a row can only stand for one. The canvas and ant-head rows stay pickable. |
| **`range(x) = __` field**, in the Colors panel, shown only while the heat map is on | The one control for what a visit count *means*. Whatever is typed after `range(x) =` is applied to every count before it is placed on the ramp, so `x` -- the default -- is the linear scale, `log(x)` separates a spiral's halving rings, and `sqrt(x)` or `pow(x, 0.25)` lift the quiet cells up the ramp where a long run would otherwise pack them into one colour. The grammar is `x`, numbers, `+ - * / // % **`, comparisons and a ternary (for a piecewise scale), and the functions `sqrt, pow, exp, log, log2, log10, abs, min, max, floor, ceil, sin, cos, tan`; `x^2` is read as `x**2` because everyone reaches for the caret. Anything outside that -- another name, an attribute, an unknown function, a statement -- is refused in the status line with the list of what is allowed, and the map keeps the last good range while the field keeps what you typed so you can fix it. A formula that compiles but has no value at a count the run is holding (`1 / (x - 8)` on an 8-visit run) is refused the same way, rather than painting a canvas that is cold for reasons nobody can see. Changing the range recolours and never resets, and like the mode it survives Clear, presets and rule edits. |
| **Status line** | Every action reports here, including rejected rule strings and which preset note is in force. |

Three things to know about launching it:

- `python app.py` must be started from `src/`. From the repo root,
  `python src/app.py` fails with `ModuleNotFoundError: No module named
  'model'`, because the bare imports resolve relative to the current directory.
- There is no `python -m app` and no console-script entry point. `app.py` sits at
  the top of the source root by design; its module docstring explains why.
- On a headless Linux machine, prefix with `QT_QPA_PLATFORM=offscreen` to build
  the window without a display - useful for smoke-testing an install over SSH.

---

## 6. Running the test suite

### 6a. The supported way

From inside `src/`:

```bash
python -m pytest                # 828 tests, ~3s
```

Useful variants, all run from `src/`:

```bash
python -m pytest -v                            # one line per test
python -m pytest tests/test_world.py -v        # a single file
python -m pytest -k "highway"                  # by test-name substring
python -m pytest -x                            # stop at the first failure
python -m pytest --lf                          # re-run only the last failures

python -m pytest --cov=model --cov=view --cov=controller --cov=utility \
                 --cov-report=term-missing     # coverage in the terminal
python -m pytest --cov=model --cov-report=html # then open htmlcov/index.html
```

Qt-dependent tests need a display on Linux. Without one, run
`QT_QPA_PLATFORM=offscreen python -m pytest`. On Nix, `antlab-test` inside
`nix develop` does exactly this (section 4d).

### 6b. From the repo root

This also works, because pytest walks up from the path you name and finds
`src/pyproject.toml`, which carries the `qt_api` and `pythonpath` settings:

```bash
python -m pytest src/tests
```

A bare `pytest` **from the repo root does not work**: it reads the root
`pyproject.toml` discussed in section 2, whose `pythonpath = ["."]` does not put
`src` on the path, so collection aborts with eleven errors of the form
`ModuleNotFoundError: No module named 'model'` (and `'view'`, `'utility'`). Use
one of the two forms above.

### 6c. What the suite covers

| File | Tests | What it covers |
|---|---:|---|
| `test_presets.py` | 98 | Every preset parses against its own visitor's grammar; the measured growth claims, including the 12-step `LLN` loop and the 3-wide `LRSN` lane |
| `test_main_window.py` | 119 | Every widget in the mock-up exists and emits its intent signal; the Stats panel's label/value rows render in order, stay unclipped, and survive both a same-labels refresh and a changing row set; the colour legend's rows stay separate and get destroyed when rebuilt; the Colors panel fills the column it is given; pressing any colour swatch names the colour slot it was, a header row has no swatch to press, the heat-map switch reports its click as an intent without painting anything, and a row of the derived heat legend cannot be picked; no widget in the toolbar or the three panels asks for a tooltip -- the legend and Stats rows are rebuilt under a still cursor, and every tooltip is a window of its own, so they used to stack up unreadable -- while the zoom overlay and the colour picker keep theirs; a Stats row that leaves the panel is hidden and kept rather than unparented and destroyed, the rows that return are the same widgets, the pool stays bounded by the labels a run can name, and no Stats row is ever a parentless -- i.e. top-level -- widget; the `range(x) =` field reports its text as typed on both Enter and tab-out, arrives only with the heat map, and paints nothing on its own |
| `test_model_stepping.py` | 95 | `LangtonAntModel.step`, notifications, reset semantics, the stay rule end to end, the rule string's two spellings (`rule_name` vs the flat `rule_string`), the colour overrides -- per state, the canvas and the ant roster position (each survives Clear, presets and rule edits; a state's drops with the state; the canvas's never does; none of it ever resets the world) -- and heat-map mode (switching it is a `COLORS_CHANGED` and nothing else, it leaves the run's steps, cells and rules exactly where they were, it survives Clear, a rule edit and a full reset, and the visit counts it reads are kept whether or not the mode was ever switched on) -- and the heat range function (accepted text is a `COLORS_CHANGED` that leaves steps, cells and rules where they were; refused text raises and leaves the previous range running and notifies nobody; the domain is checked against the counts the run is holding, and only those; the canonical spelling drops padding and reads `^` as `**`; it survives Clear, a rule edit and a full reset) |
| `test_hsv_wheel.py` | 34 | The picker's colour and geometry maths with no Qt at all: hex/HSV round trips, hue read back at 0/90/180/270 degrees, ring vs hole vs outside, clamping at the square's edges |
| `test_rule_parser.py` | 80 | Rule string to ruleset, every `RuleError` case, which grammars accept `N`, the macro grammar seen through the parser (a grammar check is applied to the expansion), and `rule_name_for` |
| `test_rule_macro.py` | 37 | The group/repeat grammar on its own: the four documented shapes, nesting, multi-digit counts, what it refuses (`()`, `0`, stray digits, unbalanced parens), and the 1000-state expansion cap |
| `test_color_picker.py` | 25 | The floating wheel: hidden until invoked, seeded from the colour being picked, parked beside the pressed swatch (for a state, the canvas or an ant head alike), ring press vs square press, one commit per pick on close, nothing on Escape or cancel |
| `test_package_structure.py` | 34 | Layer boundaries as AST guards, not comments: every `model/` and `utility/` module (including `rule_macro`, `heat_range`, `presets`, `palette`, `hsv_wheel`, `color_keys`) imports no PyQt6 and stays importable with no display; legal import spellings only, so `src/` cannot quietly become a package |
| `test_grid_view.py` | 30 | Canvas painting, `set_cell`/`clear_cell`, the state-blind `paint_cell` the heat map draws with (one item per cell, no stacking, and `set_cell` still clears on state 0), the canvas (state-0) colour and its independence from the cell items, zoom |
| `test_world.py` | 33 | Sparse cells, bounds, state counts, touched vs painted counts, the change journal the renderer drains, and the running busiest-cell count the heat ramp is scaled to (tracks the max, ignores cells never stepped, and falls back with `clear`/`reset`) | 
| `test_zoom_overlay.py` | 23 | Floating zoom control: viewport child so it costs no layout space, translucent at rest, opaque under the mouse, dark text on its own light panel |
| `test_palette.py` | 36 | The two derived ramps' maths with no Qt at all: one visit at the bottom of the heat scale and the busiest cell at the top; the mapping linear in visits (half the visits is halfway up, and one more visit costs the same at the top of a scale as at the bottom -- the log scale this replaced did not); monotonic, clamped at the top, a negative maximum refused; every place on the ramp is a colour, both ends included, and an intensity off the ramp is refused; the cool-to-hot hues themselves; a gradient rather than buckets -- 60 counts painted 60 colours, hues in order -- and a fixed count cooling as the run's maximum grows past it; and a range function applied before the count is placed on the scale -- both ends still anchored under any formula, halvings evenly spaced under `log`, roots lifting the quiet cells, a measured claim that `log(x)` separates at 600 visits what `x` cannot show, a missing value cold rather than raised, no span at all meaning every cell cold, an overshoot clamped, and a never-visited cell taking no call at all |
| `test_heat_range.py` | 39 | The `range(x)` compiler: `x`, arithmetic, `^` read as `**`, case-insensitive names, nested calls, a piecewise ternary, and every named function compiling; refused with the user's own text quoted -- a typo'd parenthesis, an implicit product, a statement, another name, an attribute, a lambda, a comprehension, a subscript, a named argument, a string or boolean literal -- with no builtin callable and a refused formula provably having run nothing; and a value that cannot be produced (divide by zero, log of a negative, an overflow) reported as NaN instead of raising, which is what `evaluates_over` and the model's refusal at the field are built on |
| `test_simulation_controller.py` | 65 | What the colour legend claims: one row per reachable state, swatches matching what the canvas paints, no rows for cleared ants. What the Stats panel claims: the world tallies, the state distribution, which ant the dropdown selected, and what happens to that selection on a tick, a preset reload or Clear; also the stay rule's tally row, its grammar hint and its refusal for the Normal ant, that one tick repaints only the cells the ants touched rather than the whole canvas, and that a batch of ticks syncs the view exactly once while still painting everything it moved. And the colour picks end to end: press a state, canvas or ant swatch, close the wheel, and the model, the canvas (cells, background brush or marker) and the legend all agree while the step count and the painted cells stay put. And the group grammar end to end: applying `(RL)3` leaves the box exactly as typed, while the model, the read-only panel and the status line all report the flat expansion. And the heat map end to end: one click repaints the same run by visit count, showing cells state colouring hides; the top of the ramp is the run's busiest cell and nothing else; the whole map follows that maximum as the run grows, including one cell stepped past everything else, which cools every other cell in the same frame it goes hottest; across a real run's counts every count wears its own colour, so the map is a gradient and not buckets; the legend names the span and offers no ramp swatch; the mode survives a preset reload and a Clear, with the scale falling back with the cells; and a tick that leaves the maximum where it was still repaints only the cell the ant touched. And the range field end to end: typing `log(x)` recolours the same run in one pass over the pattern, a rejected formula leaves the canvas alone and the field's typo intact, a range nobody changed repaints nothing, the field and the legend both name the arithmetic actually in force, the range survives a preset reload, a rule edit and a Clear, and a formula the run walks out of cools that cell instead of crashing |
| `test_visitors.py` | 23 | 4 visitors x 4 ant types; the 12 invalid pairs raise `IncompatibleAntTypeError`; the stay rule increments the cell without advancing the ant |
| `test_color_keys.py` | 11 | The swatch key that keeps a state, the canvas and an ant head from colliding on "zero", and the one wording every status line and popup title comes from |
| `test_ants.py` | 13 | `AntHead` read - turn - flip - move |
| `test_observer.py` | 13 | `Subject` / `Observer` / `Changed` |
| `test_rules.py` | 13 | The 5 shared `Rule` objects, `Rule.offset` arithmetic, the `moves` flag that tells `N` from `S`, and each ant type's grammar |
| `test_performance.py` | 7 | Tick-rate sanity bounds |

**828 tests in 20 files.**

The model, rules, parser, observer and package-structure tests import **no Qt at
all** and run in milliseconds, so they pass on a headless machine or in CI with no
display. Only the view tests need a `QApplication`. The `QTimer` is never left to
run free in a test - `controller.on_step()` is called directly - so results never
depend on how fast a machine's event loop happens to be.

Langton's ant is well studied, so published values act as an external oracle where
they apply: `test_presets.py` pins the highway period (104 steps, 22 new cells per
period), which is what catches turn-table, read/turn/flip/move-order and heading
convention regressions.

### 6d. Linting

```bash
cd src
ruff check .
ruff format .
```

Config (`line-length = 100`, `target-version = "py310"`, rules `E F I W UP B SIM`)
lives in `src/pyproject.toml`.

---

## 7. Architecture in one screen

Dependency direction is one-way: `view` -> `controller` -> `model`. The model
never imports PyQt6, so it tests with plain `pytest` and no display, and
`tests/test_package_structure.py` enforces that by parsing the source rather than
trusting the comment that says so.

| Layer | May import | May never |
|---|---|---|
| `model/` | `utility/`, stdlib | PyQt6, `view/`, `controller/` |
| `view/` | PyQt6, other `view/` modules, Qt-free `utility/` helpers | `model/`, `controller/` |
| `controller/` | anything | widget internals (`findChild`, layout poking) |
| `utility/` | stdlib only | PyQt6 |

The one exception in the table is deliberate, and it is narrower than it looks.
A view may call a `utility/` function only when that function is pure maths with
no opinion about the simulation -- `utility/hsv_wheel.py` turns a pixel into a
hue and a hue into a hex string, and the colour picker is a thin skin over it. What
the rule is really protecting is the ability to test the logic headless: maths in
`utility/` is covered by tests that never open a window, so the same maths in
`view/` would only be reachable through a `QApplication`.

The view emits **intent** signals (`start_requested`, `rule_string_applied`,
`place_ant_requested`, ...) and receives **setters** (`set_cell`, `set_world_stats`,
`set_rule_text`, ...). It never interprets the simulation. The controller is the
only object that sees both sides, and it owns the `QTimer`, because *when* to
advance the world is policy - which is also why the controller is testable without
a timer at all.

The model notifies through a single `Subject` plus a `Changed` enum (`TICKED`,
`RULES_CHANGED`, `ANTS_CHANGED`, `COLORS_CHANGED`) rather than one subject per
kind of change, so a view registers once and the enum decides what to refresh.
That matters because `COLORS_CHANGED` must not reset the world while
`RULES_CHANGED` must.

**Repaints follow what changed, not what exists.** `TICKED` fires on every ant
tick, so a `Steps: 100` frame used to run a hundred canvas diffs, marker rebuilds
and Stats panel refreshes, and each canvas diff walked *every touched cell*: 271
ms per frame on a few thousand cells, and the longer the run went the worse it
got. Three changes fixed it. `World.take_dirty()` hands the renderer the
positions the ants actually moved on; `_run_steps` coalesces a batch of ticks into
**one** view sync, since the canvas and the panel describe the world as the frame
draws it, not its history; and the Stats panel diffs its rows instead of tearing
the panel down when the row set changes, which under a stay (`N`) rule it does on
nearly every tick, because the `cells in state n` rows exist only for states some
cell currently holds. The camera is also re-fitted only when the bounds really
grew: `setSceneRect` to the same rectangle still invalidates the viewport.
Measured on the same machine and rulesets, `Steps: 100` went from 271 ms per frame
(3.7 ticks/s) to 4.3 ms for plain `LR`, and from 533 ms to 2.6 ms for `LRSN` - the
stay rule is no longer slower than an L/R ruleset.

**Visitor pattern.** `AntHead.accept(visitor)` dispatches to
`visitor.visit_<AntType>()`. Four visitors times four ant types gives 16
combinations and only 4 are valid; **the 12 invalid pairs raise
`IncompatibleAntTypeError`** instead of silently doing nothing. That is how "one
ant type per simulation" is enforced by the design rather than by a check bolted
on somewhere else. A rule string is only valid for the visitor paired with it,
because each visitor declares its own grammar in `model/rules.py::GRAMMARS`.

**Conventions**, all of them pinned by a test:

- Directions `0=up, 1=right, 2=down, 3=left`, increasing clockwise, screen
  coordinates, so up is `-y`.
- Turn offsets `L=-1, R=+1, S=0, U=+2`, applied as `(direction + offset) % 4`.
  `N` (stay) is also offset `0`, and is told apart from `S` by a `moves` flag on
  the `Rule`: the cell still increments, the visitor just skips the `advance()`.
  `N` is in the Color, Straight and UTurn grammars but not the Normal one, so
  Langton's ant cannot be given it at all.
- Left on blank: this viewer turns the left/right ant *left* on a
  blank cell, which mirrors the more common white-to-right convention. Patterns
  are identical up to reflection.
- Rule symbols are case-insensitive (`lr` means `LR`) and are named in their
  canonical upper-case spelling; whitespace is ignored, so a wrapped rule box
  may contain newlines. The editable box is never rewritten to that spelling on
  apply: what is typed there stays there, and only the labels canonicalise.
- **Two rule grammars, in one order.** The macro grammar (`model/rule_macro.py`)
  expands groups and repeat counts -- `(RL)3`, `R5L`, `((RR)2L)2` -- and only then
  does the ant type's `Grammar` check the result for symbols and length. The
  expander is grammar-blind (it never rejects a symbol) and the grammar never
  sees a parenthesis, so there is exactly one place that decides what a rule
  string *means* and one that decides what an ant type *allows*.
- **The flat string is the internal form, always.** `World.rules` stays a list
  indexed by state, so a macro rule string costs nothing at runtime: it is
  expanded once, on commit. `LangtonAntModel.rule_name` keeps the typed spelling
  (`((RR)2L)2`) purely as a label for the panels and the status line, while
  `rule_string` reports the expansion (`RRRRLRRRRL`) and is what everything else
  reads. Expansions are capped at 1000 states, and checked as they are built, so
  a mistyped nest of counts is an error message rather than an allocation stall.
- The world is a sparse `dict[(x, y)] -> WorldCell`. There is no width or height
  anywhere in the model; the grid is unbounded, and the view fits to the bounds
  the model reports.
- Changing the rules resets the world, because existing cells may hold states the
  new ruleset has no rule for.
- Colour works the other way round: **recolouring a state never resets the world.**
  State colours are derived from the ruleset's length by `utility/palette.py`, and
  what the user picks is an *override* on top of that ramp, held on
  `LangtonAntModel`. An override survives Clear, a preset reload and an edit of the
  rule box, and is dropped only when the state itself stops existing. That is the
  distinction the `Changed` enum exists to encode: `COLORS_CHANGED` repaints,
  `RULES_CHANGED` resets. The Colors panel's **reset colours** button is the one
  affordance the permanence costs, and it is disabled when nothing is customized.
- **Every colour in the Colors panel is pickable**: each cell state, the canvas
  (state 0) and each ant head. What a row's colour *is* differs, and only the
  controller knows that -- a state colour fills a cell item, the state-0 colour is
  the canvas brush behind everything (a blank cell has no item to recolour), and an
  ant row's colour is its marker's fill. Section headers print no colour, so they
  get no swatch and stay inert.
- Each pick carries a `utility.color_keys.ColorKey` -- `state:n`, `blank`, or
  `ant:i` -- because the three kinds cannot share a number space: state 0, the blank
  canvas and the first ant head are all "zero" in some numbering, and a key that
  merged them would recolour the wrong thing while looking entirely reasonable.
- **Heat-map mode** is a second colouring of the same world: `WorldCell.visit_count`
  instead of `WorldCell.state`, painted from the other ramp in `utility/palette.py`
  (`heat_color`), which interpolates hue **linearly in visits** between one visit -- the
  coldest colour the map paints -- and the run's busiest cell, which gets the hottest.
  The mode is model state (`LangtonAntModel.heatmap_enabled`) because it is a viewing
  decision that has to outlive a Clear and a preset reload, exactly like a picked colour,
  and switching it is a `COLORS_CHANGED` and never a reset. Two decisions worth keeping:
  the scale is the **live** maximum -- `World.max_visit_count`, which `World.step_cell`
  maintains per step, beside the visit it just counted, so no frame ever scans the cell
  dict to answer one number -- because a top end pinned a margin above an older maximum
  keeps colouring cells against a count the run has walked past, which is the complaint
  that retired it; and the controller (`_sync_heat_scale` / `_rescale_heat_map`) walks the
  whole pattern only on a frame where that maximum actually moved, and then paints only
  the cells whose colour the new scale changes -- a ramp cache keyed by visit count
  (`_heat_colors`) and a diff against the colour last drawn (`_painted`) do the skipping.
  Heat mode also draws cells that happen to be holding state 0 right now, which is why
  `GridView` keeps a state-blind `paint_cell` alongside `set_cell`: "state 0 means blank"
  is a rule about state colouring, and a cell's history is not a state.
- **The ramp is a gradient, not a set of bands.** An earlier design cut it into 1-12
  bands, put the count in a Colors-panel box, and gave the legend one row per band with
  the visit range that colour covered. That machinery is gone (`heat_band`, `heat_bands`,
  `heat_stop_counts`, `heat_reach`, `HEAT_MARGIN`, `LangtonAntModel.heat_stops`): a
  banded map hides the very thing a heat map is for, since the inside of a band is exactly
  what the reader has to guess, and a cell one visit away from its neighbour could look
  like a different kind of cell. Now a cell's colour is its own place on the scale, so
  where the canvas changes colour is where the run's traffic changes. The legend follows:
  it names the span (`cells (visits: 1-57, coldest to hottest, range(x) = x)`) instead of
  sampling it,
  because a row can only show one colour and a sampled handful would be colours no
  particular cell necessarily wears. `utility.palette` keeps three functions --
  `heat_intensity` (a count's place on the scale), `heat_ramp_color` (what that place
  looks like, both ends included) and `heat_color` (both for one cell) -- and a cell never
  visited is still `""`, the canvas showing through.
- **The range function says what a visit count means.** The ramp is linear on purpose, so
  a run whose traffic falls off geometrically -- a spiral, roughly halving per ring -- crowds
  half of itself into colours no eye separates, and no fixed rescaling can fix a shape that
  changes from run to run. So the panel asks for the function instead of guessing it:
  `range(x) = x` is the linear scale, `log(x)` makes every halving a constant step,
  `min(x, 40)` stops one screaming cell from flattening the rest. `model/heat_range.py`
  compiles the text: an AST whitelist of arithmetic, comparisons, a ternary, the name `x`,
  number literals and named maths functions, with attributes, subscripts, other names and
  every builtin refused, so a formula that cannot be compiled is answered with a sentence
  rather than run, and a hostile one has nothing to reach. It is a model module for the same
  reason the rule parser is -- user input with a grammar, and the grammar belongs below the
  view -- and it follows the rule box's habits too: validate eagerly, report in the user's
  terms, leave the typed text in the field so the typo can be fixed, and keep the last good
  one running. Two consequences worth naming. **The two ends stay anchored**: one visit is
  the cold end and the busiest cell the hot one whatever happens in between, because a range
  function rescales the *spacing* between counts, not which cell is the hottest -- which is
  why the legend can keep saying `1-57, coldest to hottest` under any formula, and why it
  quotes the formula alongside the span. And a **missing value is a cold cell, never a
  crash**: `1 / (x - 5)` is legal to type, and the palette reads a NaN -- or a raise -- as the
  bottom of the ramp, which is the map admitting it has no answer. The model refuses such a
  formula at the field while the run is holding a count it cannot evaluate, because that is
  where the user is looking; it does not police the rest of the run, because yanking a scale
  out from under someone mid-run is worse than one cold cell telling them the formula has
  stopped working.
- Ant colours are keyed by **roster position**, exactly as their default is
  (`utility.palette.ant_color(index)`): the colour belongs to the slot, so it is
  waiting there for the next ant placed in it rather than travelling with one that
  has been cleared away.
- Camera state (zoom, pan) lives in the view only.

Two ants sharing a cell are stepped in list order, so the second sees the state
the first just wrote and they can diverge. That is the accepted cost of the
"ants phase through each other" simplification, and it is pinned by a
test rather than left as an accident.

---

## 8. The preset notes are measured, not folklore

`model/presets.py` makes falsifiable claims - "unbounded", "slow box", "period
104" - and the textbook version of several of them turned out to be wrong once
measured against this engine. **`RRL` is emphatically unbounded** (span 5556x5558
at 100k steps, about one grid cell of span per 18 steps), and **`RRLL` keeps
creeping outward** (25x32 at 20k, 40x52 at 100k) rather than halting. Each note
states what the pattern actually does and cites the step counts the claim came
from. Boundedness cannot be proven by measurement, only disconfirmed, so the notes
say "slow-growth" instead of "bounded" - and `test_presets.py` re-checks the
claims cheap enough to re-verify, and parses every preset against its own
visitor's grammar, so a preset that drifts away from its grammar fails the suite
instead of erroring at runtime.

---

## 9. Adding a feature

1. **Model** - change behaviour in `src/model/`, with no Qt. Write the test
   first, in `tests/test_<module>.py`.
2. **View** - add the widget, give it an `objectName`, expose an intent signal for
   what the user asked for and a setter for what should appear. Test it by clicking
   it and asserting the signal fires *and* that the canvas did not change - the
   view must not act on its own clicks.
3. **Controller** - connect the intent signal to a handler that calls the model,
   then push the result into the view via setters.
4. **Integration** - add exactly one test that drives the real window end to end.

If a step seems to require breaking a rule in section 7, the design is wrong, not
the rule.

---

## 10. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `ModuleNotFoundError: No module named 'model'` (or `view`, `utility`) | You are not in `src/`. `cd src` first - it is the source root. Same message from `pytest` at the repo root: see section 6b. |
| `ModuleNotFoundError: No module named 'PyQt6'` | You installed into a different environment than the one you activated. Check `python -c "import sys; print(sys.executable)"`. |
| Every widget test fails an `isinstance(..., QWidget)` check | Two Qt bindings installed (PyQt6 and PySide6). `qt_api` is pinned to `pyqt6` in `src/pyproject.toml` - make sure pytest's rootdir is `src/` so that file is the one being read. |
| `qt.qpa.plugin: could not load the Qt platform plugin "xcb"` (Linux) | Missing system libraries: install the list in section 4c. Or run headless with `QT_QPA_PLATFORM=offscreen`. |
| PowerShell blocks `Activate.ps1` | `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`, or use `.venv\Scripts\activate.bat` from cmd.exe. |
| `conda: command not found` | Use the Anaconda Prompt, or run `conda init powershell` (or `conda init bash`) once and restart the shell. |
| `TypeError: unsupported operand type(s) for \|` on import, or `AttributeError: removesuffix` | Python older than 3.10. Recreate the environment with 3.10 or newer (section 4). |
| Status line says a rule string was rejected | Not a bug. The controller validates on commit against the current ant type's grammar; the read-only panel below the box still shows the ruleset that is actually live. |
| A group like `(RL)3` is rejected | Check which grammar is objecting. Syntax from the macro grammar - an unclosed `(`, an empty `()`, a stray digit like `3R`, a `0` count, or an expansion over 1000 states - is refused before the ant type is consulted, and the message quotes the position in the string. A length rejection quotes the expansion too (`(RL)3 expands to RLRLRL`), because the length being measured is the expanded one. |
| The rule box still shows `(RL)3` after apply, while the panel shows `RLRLRL` | Not a bug, and the box is not stale. Your text is yours to keep; the flat form the engine indexed is shown in the read-only panel and the status line. The box is only rewritten when a preset or an ant-type fallback installs different rules. |
| Small borderless windows popping over the Colors or Stats panels and vanishing before they can be read, often several deep (seen most on Windows, most with the heat map on) | Not the simulation and not a system notification. A Qt tooltip is a window of its own, and the legend and Stats rows are deleted and rebuilt under a cursor that has not moved, so hovering those panels used to re-arm the hover timer over and over. The panels carry no tooltips now - `view/main_window.py` calls no `setToolTip` - and `test_main_window.py::TestNoPanelTooltips` pins that, along with the zoom overlay and the colour picker keeping theirs because nothing rebuilds those two. The Stats panel likewise no longer *destroys* a row when its tally set changes shape (it happens on nearly every tick of a stay-rule run): a dropped row is taken out of the layout and hidden, ready to be shown again, because unparenting a widget that is on screen is the other way a panel can end up handing the window system a surface of its own. If the pop-ups are at the bottom-right of the desktop instead of under your mouse, they are Windows' own notifications: Settings > System > Notifications, and look for `python`. |


## 11. License

**Ant Lab** — Copyright © 2026 Jacob Lee.

Released under the **GNU General Public License v3.0 or later**
(`GPL-3.0-or-later`). The full text is in [LICENSE](LICENSE).

In short: you may use, study, change and redistribute this code, including
commercially, but any distribution of this work or a derivative of it must carry
the same license, keep the copyright notices, and make the source available.
The GUI is the whole point of the program, so the source you distribute includes
the PyQt6 code, not just a model library.

Two practical notes for anyone reusing it:

- **PyQt6 itself is dual-licensed** (GPL v3 or a commercial Riverbank Computing
  license). Building and distributing this viewer under GPL-3.0 is the free
  path; a Qt-for-commercial-license holder can also ship it proprietary. The
  runtime dependency list is only `PyQt6` (see `requirements.txt`), so nothing
  else narrows that choice.
- **Contributing:** anything you send for inclusion is understood to be licensed
  under the same GPL-3.0-or-later terms. There is no separate CLA to sign.

If you need the model layer under different terms (for example to link it into a
non-GPL project), say so in an issue rather than assuming the license is
negotiable after the fact.
