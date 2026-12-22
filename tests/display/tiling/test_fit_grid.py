"""FitGrid: the equal-cell grid Fit All uses."""

from __future__ import annotations

from punt_lux.display.tiling.fit_grid import FitGrid
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

HUB = HubId.stub()


def keys(*names: str) -> list[HubScopedKey]:
    return [HubScopedKey(HUB, n) for n in names]


def test_no_frames_yields_no_cells() -> None:
    assert FitGrid(Rect(0, 0, 800, 600)).cells([]) == {}


def test_a_single_frame_fills_one_cell() -> None:
    (a,) = keys("a")
    cells = FitGrid(Rect(0, 0, 800, 600)).cells([a])
    assert cells == {a: Rect(4, 4, 792, 592)}


def test_four_frames_form_a_two_by_two_grid() -> None:
    frames = keys("a", "b", "c", "d")
    cells = FitGrid(Rect(0, 0, 800, 600)).cells(frames)
    assert {round(c.x, 3) for c in cells.values()} == {4.0, 402.0}
    assert {round(c.y, 3) for c in cells.values()} == {4.0, 302.0}


def test_the_grid_starts_at_the_regions_origin() -> None:
    (a,) = keys("a")
    cells = FitGrid(Rect(50, 70, 800, 600)).cells([a])
    assert (cells[a].x, cells[a].y) == (54, 74)


def test_a_tiny_region_floors_the_cell_size() -> None:
    cells = FitGrid(Rect(0, 0, 10, 10)).cells(keys("a", "b"))
    for cell in cells.values():
        assert cell.width >= 200.0
        assert cell.height >= 150.0
