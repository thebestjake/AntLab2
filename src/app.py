"""Application bootstrap.

``build_app`` is split out from ``main`` so integration tests can create a
QApplication, assemble the MVC stack, and drive it without ``exec()`` blocking:

    from app import build_app
    app, window, controller = build_app()

Run the app from inside ./src with:

    python app.py

There is no ``python -m app``: ./src *is* the source root, so app.py sits
at the top of it and every import in the project is bare (`from model... import
...`). Adding a package __init__.py here would turn `model` into
`src.model` and break that convention -- test_package_structure.py pins
which spellings are legal.
"""

from __future__ import annotations

import sys

from PyQt6.QtWidgets import QApplication

from controller.simulation_controller import SimulationController
from model.langton_model import LangtonAntModel
from model.presets import PRESETS
from view.main_window import MainWindow


def build_app(
    argv: list[str] | None = None,
    preset_key: str = "langton",
) -> tuple[QApplication, MainWindow, SimulationController]:
    """Create the QApplication plus the model/view/controller stack.

    The model is constructed with its default visitor and then loaded by the
    controller, so there is exactly one path that installs a preset. Passing a
    pre-built model in lets an integration test pick a rare ant type without
    duplicating that path.
    """
    app = QApplication.instance() or QApplication(argv if argv is not None else sys.argv)

    window = MainWindow(preset_names=[(p.key, p.label) for p in PRESETS])
    model = LangtonAntModel()
    controller = SimulationController(window=window, model=model, preset_key=preset_key)

    return app, window, controller


def main() -> int:
    """Entry point. Returns the Qt exit code."""
    app, window, controller = build_app()
    window.show()
    try:
        return app.exec()
    finally:
        controller.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
