"""Tests for the floating colour wheel: when it appears, what a press does, and
when -- exactly once -- it commits.

The wheel's *maths* is tested in test_hsv_wheel.py with no Qt involved, so this
module is only about the widget skin over it: that it stays out of existence
between picks, that a press in the ring and a press in the square do different
things, that the preview says what a commit would apply, and that the popup has
one commit per pick no matter how many ways there are to close it.

Placement is checked against the swatch the picker was asked to sit beside, in
global screen coordinates, because that is the only sense in which "next to the
row I clicked" is observable.
"""

from __future__ import annotations

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtWidgets import QFrame, QLabel, QWidget

from model.presets import PRESETS
from utility.color_keys import ColorKey
from utility.hsv_wheel import hsv_to_hex, layout_for
from view.color_picker import WHEEL_SIZE, ColorPicker
from view.main_window import MainWindow

PRESET_NAMES = [(p.key, p.label) for p in PRESETS]

#: Legend used by every test here: the shape the controller sends -- two states,
#: the canvas row and one ant head. Every coloured row is a pick target.
LEGEND = [
    ("cells", "", None),
    ("state 1", "#ff0000", ColorKey.state(1)),
    ("state 2", "#00ff00", ColorKey.state(2)),
    ("state 0 (blank)", "#ffffff", ColorKey.blank()),
    ("ant heads (1)", "", None),
    ("NormalAntHead #0", "#c0392b", ColorKey.ant(0)),
]


@pytest.fixture()
def window(qtbot) -> MainWindow:
    widget = MainWindow(preset_names=PRESET_NAMES)
    qtbot.addWidget(widget)
    widget.set_color_rows(LEGEND)
    widget.resize(1100, 720)
    widget.show()
    qtbot.waitForWindowShown(widget)
    return widget


@pytest.fixture()
def picker(window: MainWindow) -> ColorPicker:
    return window.color_picker


def _swatch(window: MainWindow, label: str) -> QWidget:
    """The swatch in the legend row labelled *label*.

    Found by label rather than by index because the label is what the controller
    puts there, so a test that presses "state 2" is pressing the row a user would
    call state 2.
    """
    for row in window.color_rows.children():
        if not isinstance(row, QWidget):
            continue
        text = row.findChild(QLabel)
        if text is not None and text.text() == label:
            return row.findChild(QFrame, "colorSwatch")
    raise AssertionError(f"no row {label!r}")


#: The slot the picker tests aim at by default. A module-level constant rather
#: than a call in the signature, so the default is not rebuilt per call.
_STATE_1 = ColorKey.state(1)


def _open(
    window: MainWindow,
    key: ColorKey = _STATE_1,
    color: str = "#ff0000",
) -> ColorPicker:
    assert window.open_color_picker(key, color)
    return window.color_picker


class TestExistence:
    def test_it_does_not_exist_until_invoked(self, picker: ColorPicker) -> None:
        """No picker between picks: not visible, not picking, no state."""
        assert not picker.is_picking
        assert not picker.isVisible()
        assert picker.key is None

    def test_the_window_holds_one_picker_and_hands_it_out_again(self, window: MainWindow) -> None:
        """Reused, not rebuilt -- and identity is the whole claim."""
        first = _open(window)
        first.cancel()
        second = _open(window, ColorKey.state(2), color="#00ff00")
        assert second is first

    def test_a_state_with_no_row_opens_nothing(self, window: MainWindow) -> None:
        assert window.open_color_picker(ColorKey.state(9), "#ff0000") is False
        assert not window.color_picker.is_picking

    @pytest.mark.parametrize(
        "key,label",
        [
            (ColorKey.state(1), "state 1"),
            (ColorKey.blank(), "state 0 (blank)"),
            (ColorKey.ant(0), "NormalAntHead #0"),
        ],
    )
    def test_every_kind_of_colour_gets_its_own_row(
        self, window: MainWindow, key: ColorKey, label: str
    ) -> None:
        """Three kinds of colour, three separate targets, no collisions.

        This is what ``ColorKey`` exists for: state 0, ant slot 0 and the blank
        canvas are all "zero" in some numbering, and a pick key that conflated them
        would park the wheel beside the wrong row and recolour the wrong thing.
        Each one has to open on the row a user would name, and say so in its title.
        """
        assert window.open_color_picker(key, "#101010")
        picker = window.color_picker
        assert picker.key == key
        assert picker.title_label.text() == key.describe()

        swatch = _swatch(window, label)
        assert swatch is not None, f"{label!r} has no swatch to park a picker beside"
        # Rows are stacked, so vertical overlap is what identifies the anchored one:
        # a key that selected the wrong row would park the wheel somewhere else.
        row_top = swatch.mapToGlobal(swatch.rect().topLeft()).y()
        assert picker.geometry().top() <= row_top <= picker.geometry().bottom()

    def test_it_is_a_popup_so_qt_owns_its_dismissal(self, picker: ColorPicker) -> None:
        flags = picker.windowFlags()
        assert flags & Qt.WindowType.Popup
        assert flags & Qt.WindowType.FramelessWindowHint

    def test_opening_it_costs_the_legend_no_layout_room(self, window: MainWindow) -> None:
        before = window.color_scroll.geometry()
        _open(window)
        assert window.color_scroll.geometry() == before


class TestSeeding:
    def test_it_opens_on_the_colour_being_picked(self, window: MainWindow) -> None:
        wheel = _open(window, ColorKey.state(1), color="#3366cc").wheel
        assert wheel.hex_color() == "#3366cc"
        assert window.color_picker.key == ColorKey.state(1)

    def test_the_readout_says_what_a_commit_would_apply(self, window: MainWindow) -> None:
        picker = _open(window, ColorKey.state(2), color="#00ff00")
        assert picker.hex_label.text() == "#00ff00"
        assert "#00ff00" in picker.preview.styleSheet()

    def test_it_lands_beside_the_swatch_it_was_parked_on(self, window: MainWindow) -> None:
        """Anchor-relative, not absolute: the row it belongs to is the reference.

        Which side of the swatch it lands on is the view's business -- it flips to
        the other side when the popup would run off the screen -- so the assertion
        is that it is adjacent to *this* swatch on one side or the other, and that
        its strip covers the row vertically.
        """
        swatch = _swatch(window, "state 1")
        picker = _open(window)
        left_of_swatch = swatch.mapToGlobal(swatch.rect().topLeft())
        right_of_swatch = swatch.mapToGlobal(swatch.rect().topRight())
        rect = picker.geometry()

        gap_right_of = rect.left() - right_of_swatch.x()
        gap_left_of = left_of_swatch.x() - rect.right()
        assert 0 <= gap_right_of <= 16 or 0 <= gap_left_of <= 16
        assert rect.top() <= left_of_swatch.y() <= rect.bottom()


class TestPressing:
    """A press in the ring is a hue, a press in the square is a saturation and a
    value. Both are read through ``utility.hsv_wheel``, so the coordinates here
    are derived from the same layout the widget paints against -- if the two ever
    disagree about where the ring is, these tests move with it and keep passing,
    which is the point of sharing the geometry rather than duplicating it."""

    def test_pressing_the_ring_moves_the_hue(self, window: MainWindow, qtbot) -> None:
        wheel = _open(window, ColorKey.state(1), color="#ff0000").wheel
        layout = layout_for(WHEEL_SIZE)
        radius = (layout.inner_radius + layout.outer_radius) / 2.0
        top = QPoint(int(layout.center_x), int(layout.center_y - radius))

        qtbot.mousePress(wheel, Qt.MouseButton.LeftButton, pos=top)

        # 12 o'clock is 270 degrees clockwise from 3 o'clock, and the saturation
        # and value the pick started with are untouched by a hue press.
        assert wheel.hex_color() == hsv_to_hex(270.0 / 360.0, 1.0, 1.0)

    def test_pressing_the_square_moves_saturation_and_value(
        self, window: MainWindow, qtbot
    ) -> None:
        """Mid-left edge of the square: no saturation, half value, hue untouched.

        Pressed on an edge midpoint rather than a corner because the square's
        corners touch the ring, and a corner press is a hue pick by the layout's
        own partition -- which is what ``test_a_press_outside_the_wheel`` and
        test_hsv_wheel.py pin down separately.
        """
        wheel = _open(window, ColorKey.state(1), color="#ff0000").wheel
        layout = layout_for(WHEEL_SIZE)
        mid_left = QPoint(int(layout.square_left), int(layout.center_y))

        qtbot.mousePress(wheel, Qt.MouseButton.LeftButton, pos=mid_left)

        assert wheel.hsv() == pytest.approx((0.0, 0.0, 0.5))
        assert wheel.hex_color() == "#808080"

    def test_a_press_outside_the_wheel_changes_nothing(self, window: MainWindow, qtbot) -> None:
        wheel = _open(window, ColorKey.state(1), color="#3366cc").wheel

        qtbot.mousePress(wheel, Qt.MouseButton.LeftButton, pos=QPoint(1, 1))

        assert wheel.hex_color() == "#3366cc"

    def test_dragging_keeps_updating_without_committing(
        self, window: MainWindow, picker: ColorPicker, qtbot
    ) -> None:
        """The point of commit-on-close: sixty drags a second repaint nothing."""
        wheel = picker.wheel
        _open(window, ColorKey.state(1), color="#ff0000")
        layout = layout_for(WHEEL_SIZE)
        radius = (layout.inner_radius + layout.outer_radius) / 2.0
        start = QPoint(int(layout.center_x + radius), int(layout.center_y))
        finish = QPoint(int(layout.center_x), int(layout.center_y - radius))

        with qtbot.assertNotEmitted(picker.color_committed):
            qtbot.mousePress(wheel, Qt.MouseButton.LeftButton, pos=start)
            qtbot.mouseMove(wheel, pos=finish)
            qtbot.mouseRelease(wheel, Qt.MouseButton.LeftButton)

        assert wheel.hex_color() == hsv_to_hex(270.0 / 360.0, 1.0, 1.0)

    def test_the_readout_keeps_up_with_the_wheel(self, window: MainWindow, qtbot) -> None:
        """The preview is the only feedback a drag gets, so it cannot lag.

        The canvas is deliberately frozen until the pick commits, so if the
        preview did not follow the wheel the user would be picking blind.
        """
        picker = _open(window, ColorKey.state(1), color="#ff0000")
        wheel = picker.wheel
        layout = layout_for(WHEEL_SIZE)
        qtbot.mousePress(
            wheel,
            Qt.MouseButton.LeftButton,
            pos=QPoint(int(layout.square_left), int(layout.center_y)),
        )

        assert picker.hex_label.text() == wheel.hex_color() == "#808080"
        assert "#808080" in picker.preview.styleSheet()


class TestClosing:
    """Exactly one commit per pick, on close, and none on a discard.

    This is the contract the controller depends on: it rebuilds the palette, the
    canvas and the legend in reaction to a commit, so a commit fired mid-drag would
    be a repaint storm and a commit fired twice would be a wasted one.
    """

    def test_done_commits_the_colour_once(self, window: MainWindow, picker, qtbot) -> None:
        _open(window, ColorKey.state(1), color="#ff0000")
        layout = layout_for(WHEEL_SIZE)
        # Mid-bottom of the square: value 0, so black, whatever the hue is.
        qtbot.mousePress(
            picker.wheel,
            Qt.MouseButton.LeftButton,
            pos=QPoint(int(layout.center_x), int(layout.square_bottom)),
        )
        expected = picker.wheel.hex_color()

        with qtbot.waitSignal(picker.color_committed, timeout=500) as blocker:
            qtbot.mouseClick(picker.done_button, Qt.MouseButton.LeftButton)

        assert blocker.args == [ColorKey.state(1), expected]
        assert expected == "#000000"

    def test_a_second_close_after_a_commit_is_silent(
        self, window: MainWindow, picker, qtbot
    ) -> None:
        """Closing is not a pick. Only a pick that was in progress commits.

        The controller's own reaction to a commit rebuilds the legend, and a
        legend rebuild closes any picker that is open -- so without this rule a
        single pick would emit twice.
        """
        _open(window, ColorKey.state(1), color="#ff0000")
        with qtbot.waitSignal(picker.color_committed, timeout=500):
            qtbot.mouseClick(picker.done_button, Qt.MouseButton.LeftButton)

        with qtbot.assertNotEmitted(picker.color_committed):
            picker.close()

    def test_cancel_commits_nothing(self, window: MainWindow, picker, qtbot) -> None:
        _open(window, ColorKey.state(1), color="#ff0000")
        layout = layout_for(WHEEL_SIZE)
        qtbot.mousePress(
            picker.wheel,
            Qt.MouseButton.LeftButton,
            pos=QPoint(int(layout.square_left), int(layout.center_y)),
        )

        with qtbot.assertNotEmitted(picker.color_committed):
            qtbot.mouseClick(picker.cancel_button, Qt.MouseButton.LeftButton)

        assert not picker.is_picking
        assert picker.key is None

    def test_escape_is_a_discard(self, window: MainWindow, picker, qtbot) -> None:
        """Escape is the keyboard's "never mind", so it must not recolour."""
        _open(window, ColorKey.state(2), color="#00ff00")

        with qtbot.assertNotEmitted(picker.color_committed):
            qtbot.keyClick(picker, Qt.Key.Key_Escape)

        assert not picker.is_picking

    def test_hiding_it_without_a_pick_in_progress_is_silent(self, picker, qtbot) -> None:
        with qtbot.assertNotEmitted(picker.color_committed):
            picker.hide()

    def test_it_forgets_which_slot_it_was_picking_when_it_closes(
        self, window, picker, qtbot
    ) -> None:
        _open(window, ColorKey.state(2), color="#00ff00")
        qtbot.mouseClick(picker.done_button, Qt.MouseButton.LeftButton)

        assert picker.key is None
        assert not picker.is_picking


class TestRebuild:
    """The legend is rebuilt constantly -- every tick, every rule edit -- and the
    picker is anchored to one of its swatches. A picker that outlives its row is a
    dangling pointer with a paint event."""

    def test_rebuilding_the_legend_closes_an_open_picker_without_committing(
        self, window: MainWindow, picker, qtbot
    ) -> None:
        _open(window, ColorKey.state(1), color="#ff0000")

        with qtbot.assertNotEmitted(picker.color_committed):
            window.set_color_rows(LEGEND)

        assert not picker.is_picking

    def test_a_rebuilt_swatch_is_still_pressable(self, window: MainWindow, qtbot) -> None:
        """The lookup has to follow the rebuild, not remember the old rows."""
        window.set_color_rows(
            [("cells", "", None), ("state 1", "#123456", ColorKey.state(1))],
        )
        assert window.open_color_picker(ColorKey.state(1), "#123456")
        assert window.color_picker.wheel.hex_color() == "#123456"

    def test_the_picker_never_reaches_for_the_canvas_itself(self, window: MainWindow) -> None:
        """Recolouring goes out through the signal; the picker has no route to the
        grid, so it cannot repaint behind the controller's back."""
        assert window.grid_view.findChildren(ColorPicker) == []
        assert not hasattr(window.color_picker, "grid_view")
