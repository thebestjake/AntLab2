"""UI layer: PyQt6 widgets.

Views must stay "dumb":
  * they may emit signals that describe user intent (e.g. ``step_requested``)
  * they must never import from ``model`` or ``controller``
  * all state is pushed in through setter methods so views are trivially
    testable with pytest-qt's ``qtbot``.

That is why ant positions arrive as ``AntMarker`` -- a display-only NamedTuple
defined in view/grid_view.py -- instead of the model's AntHead. The renderer
gets x, y, direction and a colour, all plain values.
"""
