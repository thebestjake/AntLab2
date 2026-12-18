# Architecture diagrams

PlantUML sources in [`diagrams/`](diagrams), rendered PNGs in
[`out/`](out). The PNGs are committed on purpose: reading the design should not
require a JRE. They describe the code **as it is now** — every name in them was
read out of `src/`, not remembered, and the two structural claims they make
(layer boundaries, Qt-free model) are the same ones
`src/tests/test_package_structure.py` enforces by parsing the source.

## Re-rendering

```bash
nix run .#diagrams                                # from the repo root (Nix)
plantuml -tpng -o "$PWD/docs/out" docs/diagrams/*.puml   # anywhere PlantUML is installed
```

The output directory must be absolute: PlantUML resolves a **relative** `-o`
against each source file's own directory, so `-o docs/out` quietly writes into
`docs/diagrams/docs/out` instead. Everything runs from the repo root. PlantUML
needs a JRE and Graphviz (`dot`) for the class diagrams; the flake keeps that out
of the dev shell precisely so day-to-day work does not pull in a JVM.

## What each one is for

| Diagram | Source | Answers |
|---|---|---|
| **Layering** | [`diagrams/layers.puml`](diagrams/layers.puml) | The one-way dependency rule and who may import what: `view → controller → model`, with `utility/` reachable from view and controller only for Qt-free maths. Start here. |
| **Model** | [`diagrams/model.puml`](diagrams/model.puml) | `WorldCell`, `World`, `Rule`, `Grammar`, `SimStats`, `HeatRange`, `LangtonAntModel`, and the `Subject` / `Observer` / `Changed` root. Includes why colours are overrides and what each `Changed` value is allowed to reset. |
| **Visitor** | [`diagrams/visitor.puml`](diagrams/visitor.puml) | The 4 ant types × 4 visitors double dispatch, and how 12 of the 16 pairs are refused at runtime instead of silently doing nothing. |
| **View** | [`diagrams/view.puml`](diagrams/view.puml) | Every widget's **intent signals** (the only way out) and **setters** (the only way in) — the contract that keeps a view from acting on its own click, and why `paint_cell` exists next to `set_cell`. |
| **Controller** | [`diagrams/controller.puml`](diagrams/controller.puml) | `SimulationController`: one handler per intent signal, dispatch on `Changed`, and the two caches (`_painted`, `_heat_colors`) that make a frame cost what the tick changed. |
| **Observer** | [`diagrams/observer.puml`](diagrams/observer.puml) | The single notification channel and the reset contract carried by the `Changed` enum. |
| **UI** | [`diagrams/ui.puml`](diagrams/ui.puml) | The window as it currently lays out: toolbar, canvas with its floating zoom overlay, the Rules / Colors / Stats panels, the `range(x) =` field, and the two floating surfaces. |
| **Sequence: one tick** | [`diagrams/seq_tick.puml`](diagrams/seq_tick.puml) | Play → `QTimer` → `step()` → visitor → `World.step_cell` → the diff repaint, including the batch-depth shortcut. |
| **Sequence: a colour pick** | [`diagrams/seq_colour.puml`](diagrams/seq_colour.puml) | Swatch press → `ColorKey` → wheel → override → `COLORS_CHANGED` full repaint, and why the world is untouched. |
| **Sequence: a range function** | [`diagrams/seq_heat_range.puml`](diagrams/seq_heat_range.puml) | Typing `range(x) = log(x)`: compiled through an AST whitelist, domain-probed, then accepted (recolour) or refused (status line, field keeps the typo). |

## Reading order

`layers` → `model` → `controller` → `view` gives the static shape; the three
sequence diagrams then give the dynamic shape along the three paths that have
actually cost bugs: a tick's repaint, a colour override, and a heat-map range
change. `ui` is the one to read first if you only want to know what the buttons
are.

## Keeping them honest

They are documentation, not tests, so they drift. The cheap checks when you
touch a layer:

- A new model or utility module belongs in `MODEL_MODULES` in
  `src/tests/test_package_structure.py`, and should appear in `model.puml`.
- A new intent signal or setter on `MainWindow` belongs in `view.puml` (and in
  `test_main_window.py`, which pins the pair).
- A new `Changed` value or reset rule belongs in `observer.puml` and
  `controller.puml`.
- Commit the regenerated PNG with the changed `.puml`, so a diff of the design is
  reviewable without running PlantUML.