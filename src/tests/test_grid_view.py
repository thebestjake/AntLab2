"""Tests for GridView: painting, clearing, ant markers, zoom.

Nothing here asserts anything about ants or rules. The view receives
``set_cell(x, y, state, color)`` and ``AntMarker`` records, and the tests check
that what it draws matches what it was told -- including the two cases that used
to be wrong: a cell cycling back to state 0 must be *removed*, and markers must
survive a cell clear because an ant is not a cell.
"""

from __future__ import annotations

import pytest
from PyQt6.QtCore import QRectF

from utility.palette import DEFAULT_BLANK_COLOR
from view.grid_view import (
    MAX_ZOOM,
    MIN_ZOOM,
    AntMarker,
    GridView,
)


@pytest.fixture()
def grid(qtbot) -> GridView:
    widget = GridView(cell_size=10)
    qtbot.addWidget(widget)
    return widget


class TestCanvasColour:
    """The background brush is the colour of every unpainted cell.

    Worth its own tests because it is the one colour in the Colors panel that the
    scene's items cannot carry: a state-0 cell has no item at all, so a recolour
    that only walked cell items would change nothing at any zoom.
    """

    def test_the_canvas_starts_at_the_default(self, grid: GridView) -> None:
        assert grid.background_color() == DEFAULT_BLANK_COLOR

    def test_setting_the_canvas_colour_takes_effect(self, grid: GridView) -> None:
        grid.set_background_color("#102030")
        assert grid.background_color() == "#102030"

    def test_recolouring_the_canvas_leaves_the_cells_alone(self, grid: GridView) -> None:
        """The two colour systems must not reach into each other."""
        grid.set_cell(0, 0, 1, "#ff0000")
        grid.set_ant_markers([AntMarker(2, 2, 0, "#0000ff")])
        count, color = grid.painted_count(), grid.cell_color(0, 0)
        markers = grid.marker_count()

        grid.set_background_color("#000000")

        assert grid.painted_count() == count
        assert grid.cell_color(0, 0) == color
        assert grid.marker_count() == markers

    def test_a_state_zero_cell_still_clears_rather_than_paints(self, grid: GridView) -> None:
        """Painting the canvas is not the same as giving state 0 a fill.

        If it were, a cell cycling back to 0 would leave a block of the canvas
        colour behind instead of vanishing into it.
        """
        grid.set_background_color("#102030")
        grid.set_cell(1, 1, 2, "#00ff00")
        grid.set_cell(1, 1, 0, "")
        assert grid.painted_count() == 0
        assert grid.cell_color(1, 1) is None


class TestCellPainting:
    def test_new_cell_gets_one_item(self, grid: GridView) -> None:
        grid.set_cell(3, -4, 1, "#ff0000")
        assert grid.painted_count() == 1
        assert grid.cell_color(3, -4) == "#ff0000"

    def test_repainting_the_same_cell_does_not_add_a_second_item(self, grid: GridView) -> None:
        grid.set_cell(0, 0, 1, "#ff0000")
        grid.set_cell(0, 0, 2, "#00ff00")
        assert grid.painted_count() == 1
        assert grid.cell_color(0, 0) == "#00ff00"

    def test_state_zero_removes_the_cell(self, grid: GridView) -> None:
        """The case a multi-state ruleset makes common.

        A 4-state cell returns to 0 every fourth visit, so if state 0 painted
        instead of cleared, presets like LRU (10 touched cells, 4 painted) would
        show a solid block.
        """
        grid.set_cell(1, 1, 2, "#00ff00")
        grid.set_cell(1, 1, 0, "")
        assert grid.painted_count() == 0
        assert grid.cell_color(1, 1) is None

    def test_clearing_an_absent_cell_is_harmless(self, grid: GridView) -> None:
        grid.clear_cell(99, 99)
        assert grid.painted_count() == 0

    def test_negative_coordinates_are_drawn(self, grid: GridView) -> None:
        grid.set_cell(-7, -9, 1, "#0000ff")
        assert grid.cell_color(-7, -9) == "#0000ff"

    def test_clear_all_empties_cells_and_markers(self, grid: GridView) -> None:
        grid.set_cell(0, 0, 1, "#ff0000")
        grid.set_ant_markers([AntMarker(0, 0, 0, "#000000")])
        grid.clear_all()
        assert grid.painted_count() == 0
        assert grid.marker_count() == 0

    def test_the_same_coordinate_can_only_be_painted_once(self, grid: GridView) -> None:
        """There is no layer key any more.

        One World means one state per coordinate, so the (x, y) -> item mapping
        must be one-to-one. This is the visible half of the single-World design
        decision: two species sharing a cell is no longer representable.
        """
        grid.set_cell(2, 2, 1, "#ff0000")
        grid.set_cell(2, 2, 3, "#0000ff")
        assert grid.painted_count() == 1
        assert grid.cell_color(2, 2) == "#0000ff"


class TestPaintCell:
    """``paint_cell``: the same rect, without the state rule.

    The heat map colours a cell by its history, and a cell visited twenty times
    that happens to sit in state 0 right now is precisely the cell worth seeing --
    so the view needs a way to draw one that never asks what state it holds. What
    must not change is ``set_cell``'s rule that state 0 means blank: which of the
    two the controller calls is how it says which colouring is in force, and a
    view that decided for itself would be a view that could paint.
    """

    def test_a_cell_is_drawn_without_being_asked_its_state(self, grid: GridView) -> None:
        grid.paint_cell(4, -2, "#123456")
        assert grid.painted_count() == 1
        assert grid.cell_color(4, -2) == "#123456"

    def test_repainting_reuses_the_one_item(self, grid: GridView) -> None:
        """The heat ramp recolours a cell on nearly every tick; it must not stack rects."""
        grid.paint_cell(0, 0, "#ff0000")
        grid.paint_cell(0, 0, "#00ff00")
        assert grid.painted_count() == 1
        assert grid.cell_color(0, 0) == "#00ff00"

    def test_set_cell_still_clears_on_state_zero(self, grid: GridView) -> None:
        """Splitting the paint out of ``set_cell`` must not have moved the rule."""
        grid.set_cell(1, 1, 1, "#ff0000")
        grid.set_cell(1, 1, 0, "")
        assert grid.painted_count() == 0
        assert grid.cell_color(1, 1) is None

    def test_a_heat_painted_cell_is_removed_the_same_way(self, grid: GridView) -> None:
        """The one clearing path, whichever painted the cell."""
        grid.paint_cell(1, 1, "#00ff00")
        grid.clear_cell(1, 1)
        assert grid.painted_count() == 0

    def test_clear_all_sweeps_both_kinds_of_painted_cell(self, grid: GridView) -> None:
        grid.set_cell(0, 0, 1, "#ff0000")
        grid.paint_cell(1, 0, "#0000ff")
        grid.clear_all()
        assert grid.painted_count() == 0


class TestRebuild:
    def test_rebuild_draws_every_nonzero_cell(self, grid: GridView) -> None:
        cells = [((0, 0), 1), ((1, 1), 2), ((2, 2), 0), ((-1, -1), 1)]
        grid.rebuild(cells, lambda pos, state: "#ff0000")
        # The (2,2) state-0 entry must not create an item.
        assert grid.painted_count() == 3
        assert grid.cell_color(2, 2) is None

    def test_rebuild_fits_the_scene_to_the_content(self, grid: GridView) -> None:
        grid.rebuild([((0, 0), 1), ((10, 5), 1)], lambda pos, state: "#ff0000")
        rect = grid._scene.sceneRect()
        # cell_size is 10 and fit_to_bounds pads by 4 cells each side, so the
        # scene must reach at least x = (10 + 4) * 10.
        assert rect.right() >= 140
        assert rect.left() <= -40

    def test_rebuild_on_an_empty_world_leaves_an_empty_scene(self, grid: GridView) -> None:
        grid.rebuild([], lambda pos, state: "#ff0000")
        assert grid.painted_count() == 0
        assert grid._scene.sceneRect() == QRectF()


class TestAntMarkers:
    def test_one_marker_per_ant(self, grid: GridView) -> None:
        markers = [AntMarker(x, 0, 0, "#c0392b") for x in range(4)]
        grid.set_ant_markers(markers)
        assert grid.marker_count() == 4

    def test_setting_markers_replaces_rather_than_accumulates(self, grid: GridView) -> None:
        """Markers are rebuilt wholesale each tick, so a stale ant position must
        never linger on screen as a second arrow."""
        grid.set_ant_markers([AntMarker(0, 0, 0, "#c0392b")] * 5)
        grid.set_ant_markers([AntMarker(1, 1, 2, "#2980b9")])
        assert grid.marker_count() == 1

    def test_clear_all_and_clear_ant_markers_are_independent(self, grid: GridView) -> None:
        grid.set_cell(0, 0, 1, "#ff0000")
        grid.set_ant_markers([AntMarker(0, 0, 0, "#000")])
        grid.clear_ant_markers()
        assert grid.marker_count() == 0
        # Cells survive an ant-only clear; a preset reload clears both.
        assert grid.painted_count() == 1

    def test_marker_rotation_follows_the_direction_index(self, grid: GridView) -> None:
        """0=up, 1=right, 2=down, 3=left, clockwise -- same convention as the
        model's DELTAS, and y grows downward so index * 90 degrees is clockwise
        in scene space."""
        grid.set_ant_markers([AntMarker(0, 0, d, "#000") for d in range(4)])
        rotations = sorted(item.rotation() for item in grid._markers)
        assert rotations == [0.0, 90.0, 180.0, 270.0]

    def test_marker_centres_on_its_cell(self, grid: GridView) -> None:
        """cell_size is 10, so the marker for cell (2, 3) sits at (25, 35)."""
        grid.set_ant_markers([AntMarker(2, 3, 0, "#000")])
        position = grid._markers[0].pos()
        assert (position.x(), position.y()) == (25.0, 35.0)

    def test_markers_draw_above_cells(self, grid: GridView) -> None:
        """An ant on a painted cell has to be visible, which needs a higher
        z-value than the cell rects (which default to 0)."""
        grid.set_cell(0, 0, 1, "#ff0000")
        grid.set_ant_markers([AntMarker(0, 0, 0, "#000")])
        assert grid._markers[0].zValue() > 0


class TestZoom:
    def test_zoom_starts_at_one(self, grid: GridView) -> None:
        assert grid.zoom == 1.0

    def test_zoom_in_and_out_are_inverses(self, grid: GridView) -> None:
        grid.zoom_in()
        grid.zoom_out()
        assert grid.zoom == pytest.approx(1.0)

    def test_zoom_is_clamped_at_both_ends(self, grid: GridView) -> None:
        for _ in range(40):
            grid.zoom_in()
        assert grid.zoom == MAX_ZOOM
        for _ in range(80):
            grid.zoom_out()
        assert grid.zoom == MIN_ZOOM

    def test_set_zoom_returns_the_value_actually_used(self, grid: GridView) -> None:
        assert grid.set_zoom(1e9) == MAX_ZOOM
        assert grid.set_zoom(0) == MIN_ZOOM

    def test_cell_size_only_scales_the_scene_not_the_zoom(self, grid: GridView) -> None:
        grid.set_cell(0, 0, 1, "#ff0000")
        grid.zoom_in()
        assert grid.zoom == 1.25
        assert grid.cell_size == 10
