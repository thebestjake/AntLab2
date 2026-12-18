"""Tests for the floating zoom control: where it sits, and how it fades.

Nothing here is about zoom *values* -- GridView owns those, and test_grid_view.py
covers the clamping and the arithmetic. What this module pins down are the two
things the overlay exists for:

* it costs the surrounding layout no space, which means it must be a child of the
  canvas's viewport rather than a widget in a side column,
* it must stay out of the way until asked for, which means translucent at rest and
  opaque under the mouse, and
* it must still be legible while it is out of the way, which means its text colour
  is chosen rather than inherited -- see TestLegibility.

All three are placement/painting properties, so the assertions are mostly about
geometry, opacity and resolved colours; the intent signals are also exercised here
and through the window in test_main_window.py.
"""

from __future__ import annotations

import pytest
from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt6.QtGui import QColor, QEnterEvent, QPalette, QWheelEvent
from PyQt6.QtWidgets import QApplication

from view.grid_view import OVERLAY_MARGIN, GridView
from view.zoom_overlay import _HOVER_OPACITY, _REST_OPACITY, _TEXT_COLOR, ZoomOverlay


@pytest.fixture()
def canvas(qtbot) -> GridView:
    """A shown canvas, big enough to have a real viewport.

    Placement is computed from the viewport's size, and a hidden widget reports a
    placeholder size, so testing against an unshown view would let a wrong
    position pass.
    """
    view = GridView(cell_size=10)
    qtbot.addWidget(view)
    view.resize(500, 400)
    view.show()
    qtbot.waitForWindowShown(view)
    return view


@pytest.fixture()
def overlay(canvas: GridView, qtbot) -> ZoomOverlay:
    control = ZoomOverlay()
    canvas.set_zoom_overlay(control)
    qtbot.addWidget(control)
    return control


class TestPlacement:
    def test_the_viewport_adopts_the_overlay(self, canvas: GridView, overlay) -> None:
        """Viewport coordinates, not view or scene coordinates.

        The view includes the frame and the scrollbars, so anchoring to it would
        leave the control a scrollbar-width away from the corner, with the
        scrollbars drawing over it. A scene item, the other option, would slide
        across the grid the moment the user panned.
        """
        assert overlay.parent() is canvas.viewport()

    def test_it_sits_in_the_bottom_right_corner(self, canvas: GridView, overlay) -> None:
        viewport = canvas.viewport()
        size = overlay.sizeHint()
        assert overlay.x() == viewport.width() - size.width() - OVERLAY_MARGIN
        assert overlay.y() == viewport.height() - size.height() - OVERLAY_MARGIN
        assert overlay.width() == size.width()
        assert overlay.height() == size.height()

    def test_it_takes_no_room_in_the_layout(self, canvas: GridView) -> None:
        """The point of the whole change.

        A widget added to a layout changes the size of everything around it; a
        manually positioned child does not. The viewport's extent is decided by the
        view alone, so it is the thing worth comparing before and after.
        """
        before = (canvas.viewport().width(), canvas.viewport().height())
        canvas.set_zoom_overlay(ZoomOverlay())
        assert (canvas.viewport().width(), canvas.viewport().height()) == before

    def test_it_follows_the_corner_when_the_canvas_is_resized(
        self, canvas: GridView, overlay, qapp
    ) -> None:
        """The overlay is pinned by hand, so a resize that missed it would leave
        it stranded at whatever the old corner was."""
        canvas.resize(320, 240)
        qapp.processEvents()

        viewport = canvas.viewport()
        size = overlay.sizeHint()
        assert overlay.x() == viewport.width() - size.width() - OVERLAY_MARGIN
        assert overlay.y() == viewport.height() - size.height() - OVERLAY_MARGIN

    def test_a_canvas_smaller_than_the_control_still_positions_it_legally(
        self, canvas: GridView, overlay
    ) -> None:
        """The clamp matters: without it, a narrow canvas would push the control to
        a negative x rather than flush with the corner."""
        canvas.resize(40, 30)
        assert overlay.x() >= 0
        assert overlay.y() >= 0

    def test_a_canvas_without_an_overlay_is_fine(self) -> None:
        """Attachment is optional, so the view must not assume it owns a control --
        resizeEvent fires long before MainWindow attaches one."""
        view = GridView()
        view.resize(200, 200)
        assert view._zoom_overlay is None


class TestTranslucency:
    def test_it_starts_translucent(self, overlay: ZoomOverlay) -> None:
        """Cells under the corner have to stay readable while nobody is zooming."""
        assert overlay.opacity == pytest.approx(_REST_OPACITY)
        assert overlay.opacity < _HOVER_OPACITY

    def test_hovering_makes_it_fully_opaque(self, overlay: ZoomOverlay, qtbot) -> None:
        overlay.set_hovered(True)
        qtbot.waitUntil(lambda: overlay.opacity == pytest.approx(_HOVER_OPACITY), timeout=1000)

    def test_leaving_returns_it_to_translucent(self, overlay: ZoomOverlay, qtbot) -> None:
        overlay.set_hovered(True)
        qtbot.waitUntil(lambda: overlay.opacity == pytest.approx(_HOVER_OPACITY), timeout=1000)
        overlay.set_hovered(False)
        qtbot.waitUntil(lambda: overlay.opacity == pytest.approx(_REST_OPACITY), timeout=1000)

    def test_the_fade_is_a_graphics_effect_not_window_opacity(
        self, overlay: ZoomOverlay
    ) -> None:
        """setWindowOpacity is documented for top-level windows and is not portable
        on a child widget, so the effect is what the rest of the class asserts on."""
        assert overlay.graphicsEffect() is not None
        assert overlay.windowOpacity() == pytest.approx(1.0)

    def test_a_real_mouse_enter_fades_it_in(self, overlay: ZoomOverlay, qtbot) -> None:
        """The fade is wired to actual mouse entry, not only to the setter.

        QFrame needs WA_Hover to receive hover events at all; without the
        attribute the control would stay ghosted under the cursor.
        """
        _enter_via_platform(overlay, overlay.rect().center())
        qtbot.waitUntil(lambda: overlay.opacity == pytest.approx(_HOVER_OPACITY), timeout=1000)

    def test_a_real_mouse_leave_fades_it_back_out(self, overlay: ZoomOverlay, qtbot) -> None:
        _enter_via_platform(overlay, overlay.rect().center())
        qtbot.waitUntil(lambda: overlay.opacity == pytest.approx(_HOVER_OPACITY), timeout=1000)
        _leave_via_platform(overlay)
        qtbot.waitUntil(lambda: overlay.opacity == pytest.approx(_REST_OPACITY), timeout=1000)

    def test_crossing_onto_a_button_does_not_fade_it_back_out(
        self, overlay: ZoomOverlay, qtbot
    ) -> None:
        """The frame and its buttons are one hover region.

        A child button consumes the Enter/Leave events that would otherwise reach
        the frame, so stepping from the frame's area onto a button would drop the
        control back to translucent directly under the cursor.
        """
        _enter_via_platform(overlay, overlay.rect().center())
        qtbot.waitUntil(lambda: overlay.opacity == pytest.approx(_HOVER_OPACITY), timeout=1000)

        _send(overlay.zoom_in_button, QEvent.Type.Leave)
        _send(overlay.zoom_in_button, QEvent.Type.Enter)

        qtbot.waitUntil(lambda: overlay.opacity == pytest.approx(_HOVER_OPACITY), timeout=1000)

    def test_repeated_hover_events_at_rest_and_at_full_fade_survive(
        self, overlay: ZoomOverlay, qtbot
    ) -> None:
        """A redundant Enter over an already-opaque panel, or a Leave over an
        already-translucent one, calls set_hovered with the opacity already at
        the target -- the only path through the guard on line 155. Window
        systems emit duplicated enter/leave pairs routinely (frame + button
        boundaries in particular), and an exception raised inside an event
        handler does not just fail quietly: PyQt aborts the whole process.
        """
        _enter_via_platform(overlay, overlay.rect().center())
        qtbot.waitUntil(lambda: overlay.opacity == pytest.approx(_HOVER_OPACITY), timeout=1000)

        _enter_via_platform(overlay, overlay.rect().center())  # redundant
        _send(overlay.zoom_in_button, QEvent.Type.Enter)  # redundant via the filter
        qtbot.wait(50)
        assert overlay.opacity == pytest.approx(_HOVER_OPACITY)

        _leave_via_platform(overlay)
        qtbot.waitUntil(lambda: overlay.opacity == pytest.approx(_REST_OPACITY), timeout=1000)

        _leave_via_platform(overlay)  # redundant
        _send(overlay.zoom_in_button, QEvent.Type.Leave)  # redundant via the filter
        qtbot.wait(50)
        assert overlay.opacity == pytest.approx(_REST_OPACITY)


class TestLegibility:
    """The panel chooses its own near-white background, so it must choose its text
    colour too -- otherwise the glyphs come from the platform palette, and a machine
    in Windows dark mode hands that palette white WindowText/ButtonText. White on
    white: the percentage and the two arrows simply vanish.

    Asserted through the palette rather than through pixels because it is the value
    Qt paints with, it is exact, and it does not depend on font metrics or on the
    overlay's own fade being at a particular level.
    """

    @pytest.mark.parametrize(
        ("widget_name", "role"),
        [
            ("zoom_label", QPalette.ColorRole.WindowText),
            ("zoom_in_button", QPalette.ColorRole.ButtonText),
            ("zoom_out_button", QPalette.ColorRole.ButtonText),
        ],
    )
    def test_every_widget_that_carries_text_resolves_a_dark_foreground(
        self, overlay: ZoomOverlay, widget_name: str, role: QPalette.ColorRole
    ) -> None:
        widget = getattr(overlay, widget_name)
        assert widget.palette().color(role) == QColor(_TEXT_COLOR)

    def test_a_dark_platform_palette_cannot_bleed_into_the_panel(
        self, canvas: GridView, qtbot
    ) -> None:
        """The exact failure, reproduced instead of assumed.

        The overlay is built as a child of the viewport, so a dark viewport palette
        is what it would inherit -- which is how it ends up drawing white glyphs on
        its own light panel. Building it under that palette and re-reading the roles
        pins the override, and pins it in the order the constructor needs (palette
        before stylesheet, since QStyleSheetStyle resolves a rule's unset properties
        from the palette it is handed).
        """
        viewport = canvas.viewport()
        inherited = viewport.palette()
        for role in (
            QPalette.ColorRole.WindowText,
            QPalette.ColorRole.Text,
            QPalette.ColorRole.ButtonText,
        ):
            inherited.setColor(role, Qt.GlobalColor.white)
        viewport.setPalette(inherited)

        control = ZoomOverlay(viewport)
        canvas.set_zoom_overlay(control)
        qtbot.addWidget(control)

        assert control.zoom_label.palette().color(
            QPalette.ColorRole.WindowText
        ) != QColor(Qt.GlobalColor.white)
        for button in (control.zoom_in_button, control.zoom_out_button):
            assert button.palette().color(QPalette.ColorRole.ButtonText) == QColor(
                _TEXT_COLOR
            )

    def test_the_legibility_fix_did_not_cost_the_translucency(
        self, overlay: ZoomOverlay
    ) -> None:
        """The whole reason the control is allowed to sit on the canvas is that it
        is mostly see-through at rest; forcing dark text must not have made the
        panel opaque to get readable."""
        assert overlay.opacity == pytest.approx(_REST_OPACITY)


class TestItStaysAView:
    def test_the_zoom_label_is_the_percentage_display(self, overlay: ZoomOverlay) -> None:
        overlay.set_zoom_display(2.0)
        assert overlay.zoom_label.text() == "200%"

    def test_the_buttons_carry_the_intent_signals(self, overlay: ZoomOverlay, qtbot) -> None:
        with qtbot.waitSignals(
            [overlay.zoom_in_requested, overlay.zoom_out_requested], timeout=500
        ):
            qtbot.mouseClick(overlay.zoom_in_button, Qt.MouseButton.LeftButton)
            qtbot.mouseClick(overlay.zoom_out_button, Qt.MouseButton.LeftButton)

    def test_wheel_over_the_overlay_still_zooms(
        self, overlay: ZoomOverlay, qtbot
    ) -> None:
        """The control looks like part of the canvas, and Ctrl+wheel works over the
        canvas; a wheel that died on the panel would read as a broken shortcut."""
        with qtbot.waitSignal(overlay.zoom_in_requested, timeout=500):
            QApplication.sendEvent(overlay, _wheel(120))

    def test_a_bare_wheel_over_the_overlay_is_passed_through(
        self, overlay: ZoomOverlay, qtbot
    ) -> None:
        """Scrolling should still reach the canvas, as it does everywhere else."""
        with (
            qtbot.assertNotEmitted(overlay.zoom_in_requested),
            qtbot.assertNotEmitted(overlay.zoom_out_requested),
        ):
            QApplication.sendEvent(overlay, _wheel(120, ctrl=False))


# ------------------------------------------------------------ event helpers
def _send(widget, event_type: QEvent.Type) -> None:
    """Deliver a real Enter/Leave event, the way the window system would.

    QEvent itself is constructible, so there is no need for a fake -- and the
    event has to be a real one to travel through Qt's filter chain at all.
    """
    QApplication.sendEvent(widget, QEvent(event_type))


def _enter_via_platform(widget, at) -> None:
    """A genuine enter, which is a QEnterEvent rather than a bare QEvent."""
    point = QPointF(at)
    QApplication.sendEvent(widget, QEnterEvent(point, point, QPointF(0, 0)))


def _leave_via_platform(widget) -> None:
    _send(widget, QEvent.Type.Leave)


def _wheel(delta: int, ctrl: bool = True) -> QWheelEvent:
    modifiers = Qt.KeyboardModifier.ControlModifier if ctrl else Qt.KeyboardModifier.NoModifier
    return QWheelEvent(
        QPointF(10, 10),
        QPointF(10, 10),
        QPoint(0, 0),
        QPoint(0, delta),
        Qt.MouseButton.NoButton,
        modifiers,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
