"""A floating HSV wheel, for the colour of one cell state.

Pressed a state's swatch in the Colors legend and this appears beside it; close
it and the colour is applied. Nothing else in the app changes while it is open,
and it does not exist between picks -- one instance, built with the window, hidden
until the controller asks for it (the same arrangement the zoom overlay uses, and
for the same reason: a widget the layout never sees costs the column no space).

Design decisions that matter:

* **A wheel, not an unrolled cylinder.** Hue is a circle, so it is drawn as one:
  a ring of pure hues with the saturation/value square inscribed in its hole. The
  alternative -- a hue *strip* over an SV square -- wastes the shape and asks the
  user to aim at a 6-pixel band.
* **Qt.WindowType.Popup.** It gives the two behaviours the feature is specified
  around for free: Escape and a click outside both dismiss it, and the rest of the
  window cannot be used while it is up. That is what "the popup exists only while
  a colour is being picked" means, and it is why there is no separate close button.
* **Commit on close, one signal per pick.** Dragging the wheel updates the preview
  only. A ``color_committed`` goes out when the popup closes, so the controller can
  keep its existing rebuild-everything handler for ``COLORS_CHANGED``: one repaint
  per pick, not sixty per second, and the step counter never moves.
* **No maths in here.** The radii, the hue under a pixel and the saturation/value
  under a pixel all come from ``utility.hsv_wheel``, which is Qt-free and tested on
  its own. Painting and hit-testing therefore read the same ``WheelLayout``, and a
  marker cannot end up somewhere the mouse cannot put it.
* **Escape and Cancel discard; anything else commits.** Clicking away or pressing
  Done keeps what the preview showed, because that is the colour the user was
  aiming at. The two ways out that mean "never mind" are named for it.
"""

from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QConicalGradient,
    QImage,
    QPainter,
    QPainterPath,
    QPalette,
)
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from utility.color_keys import ColorKey
from utility.hsv_wheel import (
    hex_to_hsv,
    hsv_to_hex,
    layout_for,
    ring_hit_test,
    sv_hit_test,
)

#: Edge length of the wheel, in pixels. The picker's own width follows it.
WHEEL_SIZE = 200

#: The picker's chrome. Chosen rather than inherited for the reason the zoom
#: overlay documents: this widget paints its own background, so it owns the
#: foreground too, or a dark platform palette hands it white text on white.
_PANEL_COLOR = "#f5f5f5"
_TEXT_COLOR = "#000000"

#: Hue stops laid around the ring. Twelve is every 30 degrees, which is finer
#: than the eye can see a seam in a gradient of this size.
_HUE_STOPS = 12

_PICKER_STYLE = f"""
QFrame#colorPicker {{
    background-color: {_PANEL_COLOR};
    border: 1px solid #808080;
    color: {_TEXT_COLOR};
}}
QLabel#colorHex {{ color: {_TEXT_COLOR}; }}
QLabel#colorPickerTitle {{ color: {_TEXT_COLOR}; font-weight: bold; }}
"""


class ColorWheel(QWidget):
    """The ring plus the square, and the presses on both.

    Its own widget rather than a region the picker paints, so the mouse
    coordinates it receives are already the coordinates ``layout_for`` was asked
    for: no offset arithmetic to get wrong, and no painted region of a larger
    frame the hit-test has to remember to skip.
    """

    #: Something under the finger moved. The picker's preview listens to this:
    #: the canvas cannot change mid-drag (that is what commit-on-close protects),
    #: so the preview is the only feedback a drag gets.
    changed = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("colorWheel")
        self.setFixedSize(WHEEL_SIZE, WHEEL_SIZE)
        self._layout = layout_for(WHEEL_SIZE)
        self._hue = 0.0
        self._saturation = 1.0
        self._value = 1.0
        self._square: QImage | None = None
        self._dragging = False

    # ------------------------------------------------------------------ state
    def set_hsv(self, hue: float, saturation: float, value: float) -> None:
        """Seed the wheel from a colour. Only a hue change costs anything."""
        if hue != self._hue:
            self._hue = hue % 1.0
            self._square = None  # every pixel of the square is tinted by the hue
        self._saturation = saturation
        self._value = value
        self.update()
        self.changed.emit()

    def hsv(self) -> tuple[float, float, float]:
        return self._hue, self._saturation, self._value

    def hex_color(self) -> str:
        return hsv_to_hex(self._hue, self._saturation, self._value)

    # --------------------------------------------------------------- painting
    def _square_image(self) -> QImage:
        if self._square is None:
            side = max(int(self._layout.square_side), 1)
            image = QImage(side, side, QImage.Format.Format_RGB32)
            for y in range(side):
                value = 1.0 - (y + 0.5) / side
                for x in range(side):
                    saturation = (x + 0.5) / side
                    image.setPixelColor(
                        x, y, QColor.fromHsvF(self._hue, saturation, value)
                    )
            self._square = image
        return self._square

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        layout = self._layout
        center = QPointF(layout.center_x, layout.center_y)

        # The ring: one conical gradient, one donut. Qt lays a conical gradient's
        # stops out counter-clockwise, and this wheel's hue grows clockwise, so
        # each stop carries the hue for the *mirror* position. Getting that sign
        # backwards paints a wheel whose colours are not where a press reads them,
        # which is exactly why painting and hit-testing read the same WheelLayout.
        gradient = QConicalGradient(center, 0.0)
        for index in range(_HUE_STOPS + 1):
            position = index / _HUE_STOPS
            gradient.setColorAt(position, QColor.fromHsvF((1.0 - position) % 1.0, 1.0, 1.0))

        outer = QRectF(
            center.x() - layout.outer_radius,
            center.y() - layout.outer_radius,
            2 * layout.outer_radius,
            2 * layout.outer_radius,
        )
        hole = QPainterPath()
        hole.addEllipse(
            center.x() - layout.inner_radius,
            center.y() - layout.inner_radius,
            2 * layout.inner_radius,
            2 * layout.inner_radius,
        )
        donut = QPainterPath()
        donut.addEllipse(outer)
        painter.fillPath(donut.subtracted(hole), QBrush(gradient))

        # The square, tinted by the current hue, scaled into the inscribed rect.
        painter.drawImage(
            QRectF(
                layout.square_left,
                layout.square_top,
                layout.square_side,
                layout.square_side,
            ),
            self._square_image(),
        )
        painter.setPen(QColor(_TEXT_COLOR))
        painter.drawRect(
            QRectF(
                layout.square_left,
                layout.square_top,
                layout.square_side,
                layout.square_side,
            )
        )

        self._paint_hue_marker(painter, center, layout)
        self._paint_sv_marker(painter, layout)

    def _paint_hue_marker(self, painter: QPainter, center: QPointF, layout) -> None:
        """A tick across the ring at the current hue.

        Its angle is the same expression ``ring_hit_test`` inverts, so the tick
        sits exactly where a press would have to land to produce this hue.
        """
        radius = (layout.inner_radius + layout.outer_radius) / 2.0
        angle = math.radians(self._hue * 360.0)
        offset_x, offset_y = radius * math.cos(angle), radius * math.sin(angle)
        pen = painter.pen()
        pen.setWidth(3)
        pen.setColor(QColor(_PANEL_COLOR))
        painter.setPen(pen)
        inner_x = center.x() + offset_x * (layout.inner_radius / radius)
        inner_y = center.y() + offset_y * (layout.inner_radius / radius)
        outer_x = center.x() + offset_x * (layout.outer_radius / radius)
        outer_y = center.y() + offset_y * (layout.outer_radius / radius)
        painter.drawLine(QPointF(inner_x, inner_y), QPointF(outer_x, outer_y))

    def _paint_sv_marker(self, painter: QPainter, layout) -> None:
        """A ring in the square at the current saturation/value."""
        x = layout.square_left + self._saturation * layout.square_side
        y = layout.square_top + (1.0 - self._value) * layout.square_side
        painter.setBrush(QColor(self.hex_color()))
        painter.drawEllipse(QPointF(x, y), 5.0, 5.0)

    # ------------------------------------------------------------------ events
    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._pick_from(event.position().x(), event.position().y())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if self._dragging:
            self._pick_from(event.position().x(), event.position().y())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _pick_from(self, x: float, y: float) -> None:
        """One press, one answer: the ring wins, otherwise the square.

        ``ring_hit_test`` and ``sv_hit_test`` partition the wheel -- no pixel is
        claimed by both -- so the order does not matter. It is written in this
        order because that is the order a finger arrives in: out on the ring, then
        inward into the square.
        """
        hue = ring_hit_test(x, y, self._layout)
        if hue is not None:
            self.set_hsv(hue / 360.0, self._saturation, self._value)
            return
        point = sv_hit_test(x, y, self._layout)
        if point is not None:
            saturation, value = point
            self.set_hsv(self._hue, saturation, value)


class ColorPicker(QFrame):
    """The popup around the wheel: title, wheel, preview, hex readout, two buttons.

    One instance per window, hidden between picks. ``open_for`` is the only way it
    becomes visible, and it is called by the controller through the window -- the
    picker never decides for itself that the user wants one, and it never touches
    the canvas: only ``color_committed`` leaves this file.
    """

    #: (ColorKey, #rrggbb). Emitted once, when a pick finishes. The key says which
    #: swatch it was -- state, canvas or ant head -- because this one widget serves
    #: every colour row the legend has.
    color_committed = pyqtSignal(object, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        # Popup, not a child widget: Qt dismisses it on Escape and on a click
        # outside, and blocks the rest of the window while it is up. That is the
        # "only while a colour is being picked" requirement, given to us rather
        # than hand-rolled -- and the reason there is no close button.
        super().__init__(
            parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint
        )
        self.setObjectName("colorPicker")
        # Own background means own foreground (see _PICKER_STYLE); the children
        # inherit it because none of them sets a palette of its own.
        palette = self.palette()
        for role in (
            QPalette.ColorRole.WindowText,
            QPalette.ColorRole.Text,
            QPalette.ColorRole.ButtonText,
        ):
            palette.setColor(role, QColor(_TEXT_COLOR))
        self.setPalette(palette)
        self.setStyleSheet(_PICKER_STYLE)

        #: The colour slot being recoloured, while a pick is in progress.
        self._key: ColorKey | None = None
        self._open = False
        self._discarding = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        # Replaced by ColorKey.describe() on every open; this is only what the
        # popup would read if it were ever shown without one.
        self.title_label = QLabel("colour", self)
        self.title_label.setObjectName("colorPickerTitle")
        layout.addWidget(self.title_label)

        self.wheel = ColorWheel(self)
        self.wheel.changed.connect(self._refresh_preview)
        layout.addWidget(self.wheel)

        preview_row = QHBoxLayout()
        preview_row.setSpacing(6)
        # The preview is the reason dragging is tolerable at all: the canvas does
        # not change until the pick is committed, so this is the only place the
        # user can see the colour they are aiming at.
        self.preview = QFrame(self)
        self.preview.setObjectName("colorPreview")
        self.preview.setFixedSize(48, 20)
        preview_row.addWidget(self.preview)
        self.hex_label = QLabel("#000000", self)
        self.hex_label.setObjectName("colorHex")
        preview_row.addWidget(self.hex_label, 1)
        layout.addLayout(preview_row)

        button_row = QHBoxLayout()
        button_row.setSpacing(6)
        self.done_button = QPushButton("done", self)
        self.done_button.setObjectName("colorDoneButton")
        self.done_button.setToolTip("Apply this colour (or just click away)")
        self.cancel_button = QPushButton("cancel", self)
        self.cancel_button.setObjectName("colorCancelButton")
        self.cancel_button.setToolTip("Keep the colour it had")
        button_row.addWidget(self.done_button)
        button_row.addWidget(self.cancel_button)
        button_row.addStretch(1)
        layout.addLayout(button_row)

        self.done_button.clicked.connect(self.close)
        self.cancel_button.clicked.connect(self.cancel)

    # ------------------------------------------------------------------- state
    @property
    def key(self) -> ColorKey | None:
        """The colour slot a pick is in progress for, else None."""
        return self._key

    @property
    def is_picking(self) -> bool:
        return self._open

    def current_hex(self) -> str:
        """The colour currently under the user's finger."""
        return self.wheel.hex_color()

    def open_for(self, key: ColorKey, hex_color: str, anchor: QWidget) -> None:
        """Show the wheel beside *anchor*, seeded from *hex_color*, for *key*.

        The title is the key's own wording rather than the legend row's label: a
        popup that just said "NormalAntHead #3" would not say that the colour
        belongs to roster slot 0 and will be waiting there for the next ant.
        """
        self._key = key
        self._open = True
        self._discarding = False
        self.title_label.setText(key.describe())
        self.wheel.set_hsv(*hex_to_hsv(hex_color))
        self._refresh_preview()
        self._place_beside(anchor)
        self.show()
        self.raise_()

    def cancel(self) -> None:
        """Close without a commit -- the named way out that means "never mind"."""
        self._discarding = True
        self.close()

    def _refresh_preview(self) -> None:
        color = self.wheel.hex_color()
        self.preview.setStyleSheet(f"background-color: {color}; border: 1px solid #444;")
        self.hex_label.setText(color)

    def _place_beside(self, anchor: QWidget) -> None:
        """Park the popup just right of the swatch that was pressed.

        Right of, and one row up: the legend's swatches are at the far right of the
        window, so this is the side with room. If the popup would run off the
        screen it goes to the other side of the swatch instead -- the alternative
        is a picker the user cannot see, for the one action that needs looking at.
        """
        gap = 8
        size = self.sizeHint()
        screen = anchor.screen().availableGeometry()
        top_right = anchor.mapToGlobal(anchor.rect().topRight())
        x = top_right.x() + gap
        if x + size.width() > screen.right():
            top_left = anchor.mapToGlobal(anchor.rect().topLeft())
            x = top_left.x() - size.width() - gap
        y = top_right.y() - gap
        y = max(screen.top(), min(y, screen.bottom() - size.height()))
        self.move(x, y)

    # ------------------------------------------------------------------ events
    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if event.key() == Qt.Key.Key_Escape:
            # Accepted, not passed on: a Popup that handles Escape itself closes
            # through Qt's own path, which would land in hideEvent and read as a
            # completed pick. Escape is a discard.
            self.cancel()
            event.accept()
            return
        super().keyPressEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt naming
        """The one and only place ``color_committed`` is emitted.

        Every way out of the popup -- Done, a click outside, the window closing --
        ends up here, so the rule "commit once, on close" has a single home. The
        flags are cleared *before* the emit because committing runs the
        controller's COLORS_CHANGED path, which rebuilds the legend, and a rebuild
        closes any picker still pointing at the row it just deleted. Letting that
        re-enter this method is how one pick turns into two.
        """
        key = self._key
        color = self.wheel.hex_color() if key is not None else ""
        self._open = False
        self._key = None
        committing = key is not None and not self._discarding
        self._discarding = False
        if committing:
            self.color_committed.emit(key, color)
        super().hideEvent(event)
