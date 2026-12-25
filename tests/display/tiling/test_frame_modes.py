"""FrameModes: tiling, full screen, and placement by them."""

from __future__ import annotations

from punt_lux.display.tiling.frame_modes import FrameModes
from punt_lux.display.tiling.placement import Mode, Placement
from punt_lux.display.tiling.tiled_area import TiledArea
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

REGION = Rect(0, 0, 1000, 600)
A = HubScopedKey(HubId.stub(), "a")
B = HubScopedKey(HubId.stub(), "b")
AREA = TiledArea()
AREA.fit(REGION)
AREA.insert(A, ())
AREA.insert(B, (A,))


def test_a_frame_is_tiled_by_default() -> None:
    placed = FrameModes(set()).placement(A, A, AREA)
    assert placed == Placement(Mode.TILED, AREA.rects[A])


def test_a_floating_frame_is_free_to_open_at_its_content_size() -> None:
    assert FrameModes({A}).placement(A, A, AREA) == Placement.free()


def test_floating_is_read_when_the_frame_is_placed() -> None:
    floating: set[HubScopedKey] = set()
    modes = FrameModes(floating)
    floating.add(A)
    assert modes.placement(A, A, AREA).mode is Mode.FREE


def test_full_screen_fills_the_selected_frame_and_hides_the_rest() -> None:
    modes = FrameModes(set())
    modes.toggle_full()
    assert modes.placement(A, A, AREA) == Placement(Mode.FULLSCREEN, REGION)
    assert modes.placement(B, A, AREA) == Placement.hidden()


def test_set_full_off_gives_the_region_back() -> None:
    modes = FrameModes(set())
    modes.toggle_full()
    modes.set_full(on=False)
    assert modes.is_full is False


def test_a_frame_is_free_while_tiling_is_off() -> None:
    modes = FrameModes(set())
    modes.set_tiling(on=False)
    assert modes.placement(A, A, AREA) == Placement.free()


def test_tiling_is_on_until_turned_off() -> None:
    modes = FrameModes(set())
    assert modes.is_tiling is True
    modes.set_tiling(on=False)
    assert modes.is_tiling is False
