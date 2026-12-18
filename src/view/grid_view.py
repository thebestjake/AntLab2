"""The canvas: a scrollable, zoomable grid, one rect per painted cell.

This is the "canvas" box in the mock-up. Design decisions that matter:

* **QGraphicsScene/QGraphicsView**, not a hand-painted QWidget. A scene has a
  coordinate system that goes negative (ants wander into negative coords),
  built-in scrollbars, and per-item repaints. A QWidget + paintEvent would mean
  deriving the viewport transform by hand.
* **One QGraphicsRectItem per painted cell**, created lazily, keyed by ``(x, y)``.
  Cost scales with the pattern, not the viewport. There is no layer in the key
  because there is only one field: the Visitor pattern puts one ruleset on one
  World, so a coordinate has exactly one state. Which cells deserve an item at
  all is the caller's call, not the view's: state colouring leaves a state-0 cell
  unpainted (``set_cell``), while visit-count colouring paints it (``paint_cell``)
  because a busy cell is interesting even when it currently holds 0.
* The view never interprets the simulation. It receives
  ``set_cell(x, y, state, color)`` and draws, which is what keeps it testable
  with qtbot.
* **Ant markers are separate items**, not a repainted cell. A cell's colour is
  decided by its state; an ant sitting on it must not overwrite that, and
  several ants may share one cell. Markers are also the only way to see an ant
  at all in presets where the cell the ant leaves cycles back to state 0.
* **The zoom control is an overlay on the viewport**, not a panel beside the
  canvas. See ``view/zoom_overlay.py``: it costs the surrounding layout no space,
  is translucent until hovered, and is re-pinned to the bottom-right corner on
  every resize.

Scene coordinates are grid coordinates scaled by ``cell_size``. y grows
downward, matching the model's "up = -y" convention, which also makes the
direction rotation a plain clockwise multiple of 90 degrees.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import NamedTuple

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QPainter, QPen, QPolygonF, QWheelEvent
from PyQt6.QtWidgets import (
    QFrame,
    QGraphicsPolygonItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
    QSizePolicy,
    QWidget,
)

from utility.palette import DEFAULT_BLANK_COLOR

MIN_ZOOM = 0.05
MAX_ZOOM = 20.0

#: The gap between a floating overlay and the canvas's edges. Lives here rather
#: than on the overlay: the canvas owns its viewport, so the canvas decides how
#: far in from the edge anything pinned to it sits.
OVERLAY_MARGIN = 10

# Cells are filled edge to edge, so they need a pen-less brush. addRect does NOT
# accept Qt.PenStyle.NoPen directly - it wants a QPen - which is why this is a
# module-level QPen rather than an inline enum.
NO_PEN = QPen(Qt.PenStyle.NoPen)

# Marker triangle: tip at -0.5 of the cell, base at +0.35, so it still reads as
# an arrow at the small zoom a 100k-cell run needs.
_MARKER_TIP = -0.5
_MARKER_BASE = 0.35
_MARKER_HALF_WIDTH = 0.32


class AntMarker(NamedTuple):
    """What the view needs to know about an ant: where, which way, what colour.

    A display-only descriptor, so the view never has to import the model's
    AntHead and the widget layer stays free of simulation types.
    """

    x: int
    y: int
    direction: int
    color: str


class GridView(QGraphicsView):
    """Scrollable grid view. Read-only with respect to the simulation."""

    def __init__(self, cell_size: int = 6, parent=None) -> None:
        super().__init__(parent)
        self.cell_size = cell_size
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self._items: dict[tuple[int, int], QGraphicsRectItem] = {}
        self._markers: list[QGraphicsPolygonItem] = []
        self._zoom = 1.0

        self.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setBackgroundBrush(QColor(DEFAULT_BLANK_COLOR))
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setObjectName("gridView")
        # GridView builds no overlay of its own -- MainWindow owns every widget, as
        # it owns the toolbar, the sidebar and the canvas -- but the view has to
        # know about the one it is handed: the overlay is a viewport child, and the
        # viewport is sized by QGraphicsView, so only this class can keep it in the
        # corner.
        self._zoom_overlay: QWidget | None = None

    # -- floating zoom control -----------------------------------------------

    def set_zoom_overlay(self, overlay: QWidget) -> None:
        """Float *overlay* over the canvas's bottom-right corner.

        The overlay is parented to the *viewport* -- the widget that actually
        shows the grid, excluding the frame and the scrollbars -- so its
        coordinates are viewport coordinates and it stays glued to the corner
        through every scroll and zoom. A scene item would have slid across the
        grid instead, and would have needed a brush of its own to stay readable
        over painted cells.

        The re-parenting happens here rather than at the call site: the viewport
        is a child this view creates itself, and no caller should have to know
        that.
        """
        overlay.setParent(self.viewport())
        self._zoom_overlay = overlay
        self._place_zoom_overlay()

    def _place_zoom_overlay(self) -> None:
        """Re-pin the overlay to the viewport's bottom-right corner.

        Driven from the resize/show events rather than a layout: the overlay is a
        child of the viewport, and QGraphicsView lays the viewport out itself, so
        there is no layout here to hand it to.

        The math is done here against plain QWidget calls -- ``sizeHint`` and
        ``setGeometry`` -- rather than by asking the overlay where it wants to go.
        That keeps the overlay a widget with no opinion about the canvas's
        geometry, and keeps the one place that knows the viewport's size the class
        that owns it.
        """
        if self._zoom_overlay is None:
            return
        viewport = self.viewport()
        size = self._zoom_overlay.sizeHint()
        self._zoom_overlay.setGeometry(
            max(viewport.width() - size.width() - OVERLAY_MARGIN, 0),
            max(viewport.height() - size.height() - OVERLAY_MARGIN, 0),
            size.width(),
            size.height(),
        )
        # The overlay is added after the viewport exists, and a repaint of the
        # grid does not know about it; raising it keeps the control on top of
        # whatever the view draws underneath.
        self._zoom_overlay.raise_()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        """A scrollbar appearing is a resize, and it moves the corner."""
        super().resizeEvent(event)
        self._place_zoom_overlay()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt naming
        """A hidden view has no real viewport size yet; place it once it does."""
        super().showEvent(event)
        self._place_zoom_overlay()

    # -- the canvas itself -----------------------------------------------------

    def set_background_color(self, hex_color: str) -> None:
        """Recolour the canvas, which is what every unpainted cell looks like.

        State 0 is not drawn, so this is the only way a blank cell can change
        colour. Nothing about the painted cells or the scene rect moves: like every
        other colour change this is display only.
        """
        self.setBackgroundBrush(QColor(hex_color))

    def background_color(self) -> str:
        """The canvas colour as ``#rrggbb``, for the tests that check the legend
        and the canvas agree."""
        return self.backgroundBrush().color().name()

    # -- cell painting -------------------------------------------------------

    def set_cell(self, x: int, y: int, state: int, color: str) -> None:
        """Draw one cell. ``state == 0`` removes it, since 0 means blank."""
        if state == 0:
            self.clear_cell(x, y)
            return

        self.paint_cell(x, y, color)

    def paint_cell(self, x: int, y: int, color: str) -> None:
        """Draw or recolour the rect at ``(x, y)``, whatever state that cell holds.

        The state-blind half of ``set_cell``. The heat map needs it: a cell
        visited twenty times that happens to sit in state 0 right now is precisely
        the cell worth showing, and "0 means blank" is a rule about *state*
        colouring that has nothing to say about a cell's history. Kept separate
        rather than special-cased inside ``set_cell`` so that rule stays the
        single reason a state-0 cell has no item on screen.

        Like ``set_cell``, a repaint of an already-drawn cell only touches the
        brush when the colour actually differs.
        """
        key = (x, y)
        item = self._items.get(key)
        if item is None:
            rect = QRectF(x * self.cell_size, y * self.cell_size, self.cell_size, self.cell_size)
            item = self._scene.addRect(rect, NO_PEN, QBrush(QColor(color)))
            self._items[key] = item
        elif item.brush().color().name() != QColor(color).name():
            item.setBrush(QBrush(QColor(color)))

    def clear_cell(self, x: int, y: int) -> None:
        item = self._items.pop((x, y), None)
        if item is not None:
            self._scene.removeItem(item)

    def clear_all(self) -> None:
        for item in self._items.values():
            self._scene.removeItem(item)
        self._items.clear()
        self.clear_ant_markers()
        self._scene.setSceneRect(QRectF())

    def painted_count(self) -> int:
        """Number of live cell items -- how tests assert view/model sync."""
        return len(self._items)

    def cell_color(self, x: int, y: int) -> str | None:
        """Brush colour of a drawn cell, or None if it is not drawn."""
        item = self._items.get((x, y))
        return item.brush().color().name() if item is not None else None

    # -- ant markers ---------------------------------------------------------

    def set_ant_markers(self, markers: Sequence[AntMarker]) -> None:
        """Replace every ant marker with *markers*.

        Rebuilt wholesale each tick rather than patched in place. There are at
        most a handful of ants while there can be tens of thousands of cells, so
        the thing worth keeping incremental is the cell path, not this one.
        """
        self.clear_ant_markers()
        for marker in markers:
            self._markers.append(self._add_marker(marker))

    def clear_ant_markers(self) -> None:
        for item in self._markers:
            self._scene.removeItem(item)
        self._markers.clear()

    def marker_count(self) -> int:
        return len(self._markers)

    def _add_marker(self, marker: AntMarker) -> QGraphicsPolygonItem:
        size = self.cell_size
        triangle = QPolygonF([
            QPointF(0.0, _MARKER_TIP * size),
            QPointF(-_MARKER_HALF_WIDTH * size, _MARKER_BASE * size),
            QPointF(_MARKER_HALF_WIDTH * size, _MARKER_BASE * size),
        ])
        item = QGraphicsPolygonItem(triangle)
        # Built pointing up around its own origin, so the ant's direction index
        # (0=up, 1=right, 2=down, 3=left) is a clockwise quarter turn each --
        # which is exactly how Qt rotates, because y grows downward.
        item.setRotation(90.0 * marker.direction)
        item.setPos((marker.x + 0.5) * size, (marker.y + 0.5) * size)
        item.setBrush(QBrush(QColor(marker.color)))
        item.setPen(NO_PEN)
        item.setZValue(10)
        self._scene.addItem(item)
        return item

    # -- bulk redraw ---------------------------------------------------------

    def rebuild(self, cells: Iterable[tuple[tuple[int, int], int]], color_for) -> None:
        """Wipe and redraw every cell.

        *cells* yields ``((x, y), state)`` pairs; *color_for* takes
        ``((x, y), state)`` and returns a hex colour. Used after a preset or rule
        change; the tick path uses :meth:`set_cell` for single-cell updates.
        """
        self.clear_all()
        min_x = min_y = max_x = max_y = None
        for pos, state in cells:
            if state == 0:
                continue
            x, y = pos
            self.set_cell(x, y, state, color_for(pos, state))
            min_x = x if min_x is None else min(min_x, x)
            min_y = y if min_y is None else min(min_y, y)
            max_x = x if max_x is None else max(max_x, x)
            max_y = y if max_y is None else max(max_y, y)
        if min_x is not None:
            self.fit_to_bounds((min_x, min_y, max_x, max_y))

    def fit_to_bounds(self, bounds: tuple[int, int, int, int]) -> None:
        """Grow the scene rect past the painted area so scrollbars make sense."""
        min_x, min_y, max_x, max_y = bounds
        pad = self.cell_size * 4
        self._scene.setSceneRect(
            QRectF(
                (min_x - pad) * self.cell_size,
                (min_y - pad) * self.cell_size,
                (max_x - min_x + 2 * pad) * self.cell_size,
                (max_y - min_y + 2 * pad) * self.cell_size,
            )
        )

    # -- zoom ----------------------------------------------------------------

    @property
    def zoom(self) -> float:
        return self._zoom

    def set_zoom(self, factor: float) -> float:
        """Absolute zoom, clamped to MIN_ZOOM..MAX_ZOOM. Returns the value used."""
        factor = max(MIN_ZOOM, min(MAX_ZOOM, factor))
        if factor != self._zoom:
            self.scale(factor / self._zoom, factor / self._zoom)
        self._zoom = factor
        return factor

    def zoom_in(self) -> float:
        return self.set_zoom(self._zoom * 1.25)

    def zoom_out(self) -> float:
        return self.set_zoom(self._zoom / 1.25)

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802 - Qt naming
        """Ctrl+wheel zooms; a bare wheel scrolls, which is Qt's default."""
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if event.angleDelta().y() > 0:
                self.zoom_in()
            else:
                self.zoom_out()
            event.accept()
            return
        super().wheelEvent(event)
