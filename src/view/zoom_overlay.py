"""Zoom controls that float over the bottom-right corner of the canvas.

Zoom used to be a QGroupBox at the bottom of the right-hand column. That column
is shared with Rules and the colour legend, and the legend's height is decided by
the ruleset plus however many ants the user places, so a panel holding three tiny
controls was spending a slice of a column that is already scarce -- and the
controls were nowhere near the thing they change. The overlay draws them on top of
the canvas, where they cost the layout nothing and sit exactly where the zooming
happens.

Design decisions that matter:

* **A child of the canvas viewport, not a scene item.** A ``QGraphicsItem`` lives
  in scene coordinates, so it would slide across the grid as the user pans or
  zooms, and would need a brush of its own to stay readable over painted cells. A
  child QWidget lives in viewport coordinates, so pinning it to the viewport's
  bottom-right keeps it anchored through every scroll, zoom and resize.
* **Fades in on hover rather than hiding.** A permanently opaque panel over the
  canvas covers cells, and a hidden one cannot be found. ``_REST_OPACITY`` leaves
  it clearly see-through while it is being ignored, and it animates to fully
  opaque when the mouse enters -- the frame and its buttons count as one hover
  region, which is why the buttons carry ``Enter/Leave`` filters of their own.
* **Its text colour is chosen, not inherited.** The panel paints its own light
  chrome and sits over a canvas GridView pins to white, so it owns the background
  -- and a widget that owns its background owns its foreground. Left to the platform
  palette, a machine in Windows dark mode (Qt >= 6.7 follows the OS colour scheme on
  the windowsvista style) hands the glyphs white, and the percentage and the two
  arrows disappear into the panel. ``_TEXT_COLOR`` feeds both the stylesheet and an
  explicit palette, and it is what keeps the control readable at ``_REST_OPACITY``
  instead of only once the mouse arrives.
* **The fade drives a ``QGraphicsOpacityEffect``, not ``setWindowOpacity``.**
  That property is documented for top-level windows and is not portable on a
  child widget. An opacity effect composites the widget and its children on every
  platform, and ``QPropertyAnimation`` can animate its ``opacity`` directly.
* **Still only intent signals.** Like every other widget in the view, it emits
  "zoom in" / "zoom out" and knows nothing about MIN_ZOOM, the model, or the
  controller. ``set_zoom_display`` writes the percentage into its label, exactly
  as the old panel's label was written.
"""

from __future__ import annotations

from PyQt6.QtCore import (
    QAbstractAnimation,
    QEvent,
    QPropertyAnimation,
    Qt,
    pyqtSignal,
)
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

#: Opacity while the mouse is elsewhere. Low enough that the cells underneath
#: stay readable, high enough that the controls remain findable at a glance.
_REST_OPACITY = 0.35

#: Opacity while the mouse is inside the overlay (buttons included).
_HOVER_OPACITY = 1.0

#: Milliseconds of fade: long enough to read as a fade, short enough that the
#: control feels instant to reach for.
_FADE_MS = 120

#: Text colour, chosen rather than inherited, and shared by the stylesheet and the
#: palette below so there is one answer to "what colour are the glyphs".
#:
#: The reason this is not left to the platform palette: the overlay *paints its own
#: light chrome* (and sits over a white canvas, which GridView pins to #ffffff). A
#: machine whose platform palette is dark -- Windows in dark mode, which Qt >= 6.7
#: honours by handing the windowsvista style white WindowText/ButtonText -- then
#: draws white glyphs on a near-white panel over a white canvas. Invisible. A
#: widget that decides its own background has to decide its foreground too.
_TEXT_COLOR = "#000000"

# Alpha is part of the chrome as well as the widget opacity, so the panel reads
# as glass even when it is fully faded in. rgba() is the one colour spelling
# QStyleSheetStyle accepts for alpha in a stylesheet.
_OVERLAY_STYLE = f"""
QFrame#zoomOverlay {{
    background-color: rgba(245, 245, 245, 170);
    border: 1px solid rgba(120, 120, 120, 150);
    border-radius: 6px;
    color: {_TEXT_COLOR};
}}
QPushButton#zoomInButton, QPushButton#zoomOutButton {{
    background-color: rgba(255, 255, 255, 200);
    border: 1px solid rgba(120, 120, 120, 150);
    border-radius: 4px;
    padding: 1px 6px;
    color: {_TEXT_COLOR};
}}
QPushButton#zoomInButton:hover, QPushButton#zoomOutButton:hover {{
    background-color: rgba(255, 255, 255, 255);
    color: {_TEXT_COLOR};
}}
QLabel#zoomLabel {{
    background: transparent;
    border: none;
    color: {_TEXT_COLOR};
}}
"""


class ZoomOverlay(QFrame):
    """``[^ 100% v]`` parked in the canvas's bottom-right corner."""

    zoom_in_requested = pyqtSignal()
    zoom_out_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("zoomOverlay")
        # Palette first, stylesheet second: QStyleSheetStyle resolves a rule's
        # unset properties from the palette it is handed, so a dark-text base means
        # even the parts of the widget the sheet does not name (its tooltip, a
        # style that ignores QSS text colours) stay dark. The children inherit it
        # because none of them sets a palette of its own.
        palette = self.palette()
        for role in (
            QPalette.ColorRole.WindowText,
            QPalette.ColorRole.Text,
            QPalette.ColorRole.ButtonText,
        ):
            palette.setColor(role, QColor(_TEXT_COLOR))
        self.setPalette(palette)
        self.setStyleSheet(_OVERLAY_STYLE)

        # The fade. setWindowOpacity is documented for top-level windows and is
        # not portable on a child widget, so the translucency is a graphics effect
        # instead: it composites this frame *and its children*, which is what lets
        # one animation on the effect's `opacity` fade the buttons and the
        # percentage along with the panel.
        self._opacity = QGraphicsOpacityEffect(self)
        self._opacity.setOpacity(_REST_OPACITY)
        self.setGraphicsEffect(self._opacity)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(4)

        self.zoom_in_button = QPushButton("^")
        self.zoom_in_button.setObjectName("zoomInButton")
        self.zoom_in_button.setToolTip("Zoom in")
        layout.addWidget(self.zoom_in_button)

        self.zoom_label = QLabel("100%")
        self.zoom_label.setObjectName("zoomLabel")
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.zoom_label)

        self.zoom_out_button = QPushButton("v")
        self.zoom_out_button.setObjectName("zoomOutButton")
        self.zoom_out_button.setToolTip("Zoom out")
        layout.addWidget(self.zoom_out_button)

        # QFrame does not report a hover under the mouse on its own; without this
        # the overlay only brightens when a button is hit, and the gap between the
        # widgets would fall back to translucent mid-hover.
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        for widget in (self.zoom_in_button, self.zoom_out_button):
            # A child button steals the Enter/Leave events from the frame, so
            # crossing a button edge would otherwise fade the overlay back out
            # under the cursor. Filtering the same handlers on the buttons makes
            # the whole control one hover region.
            widget.installEventFilter(self)

        self._fade = QPropertyAnimation(self._opacity, b"opacity", self)
        self._fade.setDuration(_FADE_MS)

        self.zoom_in_button.clicked.connect(self.zoom_in_requested.emit)
        self.zoom_out_button.clicked.connect(self.zoom_out_requested.emit)

    # ------------------------------------------------------------------ setters
    def set_zoom_display(self, zoom: float) -> None:
        self.zoom_label.setText(f"{zoom * 100:.0f}%")

    @property
    def opacity(self) -> float:
        """Current fade, for tests and for restarting the animation mid-fade."""
        return float(self._opacity.opacity())

    def set_hovered(self, hovered: bool) -> None:
        """Fade to opaque while hovered, back to translucent when not.

        The start value is read rather than assumed, because a mouse that crosses
        the border and comes straight back calls this mid-animation; restarting
        from the target instead of the current value would visibly snap.
        """
        target = _HOVER_OPACITY if hovered else _REST_OPACITY
        current = self.opacity
        # state(), not isActive(): isActive() is missing from the QAbstractAnimation
        # binding in PyQt6 6.11 / Qt 6.12 (nixpkgs-unstable at the time of writing),
        # and hitting it aborts the whole process -- exceptions raised inside event
        # handlers do not unwind, they terminate. state() is the portable spelling.
        at_target = abs(current - target) < 1e-6
        idle = self._fade.state() == QAbstractAnimation.State.Stopped
        if at_target and idle:
            return
        self._fade.stop()
        self._fade.setStartValue(current)
        self._fade.setEndValue(target)
        self._fade.start()

    # ------------------------------------------------------------------- events
    def eventFilter(self, event, watched) -> bool:  # noqa: N802 - Qt naming
        if watched in (self.zoom_in_button, self.zoom_out_button):
            if event.type() == QEvent.Type.Enter:
                self.set_hovered(True)
            elif event.type() == QEvent.Type.Leave:
                self.set_hovered(False)
        return super().eventFilter(event, watched)

    def enterEvent(self, event) -> None:  # noqa: N802 - Qt naming
        self.set_hovered(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt naming
        self.set_hovered(False)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt naming
        """Swallow presses that land on the frame, not on a button.

        The canvas behind uses ScrollHandDrag, so a press that reached it through
        the translucent panel would start a pan while the cursor looked like it
        was on the control.
        """
        event.accept()

    def wheelEvent(self, event) -> None:  # noqa: N802 - Qt naming
        """Ctrl+wheel over the panel still zooms, as it does over the canvas.

        The overlay is deliberately transparent-looking, so a cursor resting on it
        reads as "over the canvas", and dropping the event there would make
        Ctrl+wheel silently do nothing.
        """
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if event.angleDelta().y() > 0:
                self.zoom_in_requested.emit()
            else:
                self.zoom_out_requested.emit()
            event.accept()
            return
        event.ignore()
