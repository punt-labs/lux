"""FrameModes: the floating set, full screen, and placement by them."""

from __future__ import annotations

from punt_lux.display.tiling.frame_modes import FrameModes
from punt_lux.display.tiling.placement import Mode, Placement
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

REGION = Rect(0, 0, 1000, 600)
A = HubScopedKey(HubId.stub(), "a")
B = HubScopedKey(HubId.stub(), "b")
TILES = {A: Rect(0, 0, 500, 600), B: Rect(500, 0, 500, 600)}


def test_a_frame_is_tiled_by_default() -> None:
    placed = FrameModes().placement(A, A, REGION, TILES)
    assert placed == Placement(Mode.TILED, TILES[A])


def test_toggle_float_reports_whether_the_frame_floats_now() -> None:
    modes = FrameModes()
    assert modes.toggle_float(A) is True
    assert modes.toggle_float(A) is False


def test_a_floating_frame_is_placed_centred_at_sixty_percent() -> None:
    modes = FrameModes()
    modes.toggle_float(A)
    placed = modes.placement(A, A, REGION, TILES)
    assert placed == Placement(Mode.FLOATING, Rect(200, 120, 600, 360))


def test_later_floating_frames_cascade() -> None:
    modes = FrameModes()
    modes.toggle_float(A)
    modes.toggle_float(B)
    assert modes.placement(B, A, REGION, TILES).rect == Rect(230, 150, 600, 360)


def test_forget_drops_a_floating_frame() -> None:
    modes = FrameModes()
    modes.toggle_float(A)
    modes.forget(A)
    assert modes.placement(A, A, REGION, TILES).mode is Mode.TILED


def test_full_screen_fills_the_selected_frame_and_hides_the_rest() -> None:
    modes = FrameModes()
    modes.toggle_full()
    assert modes.placement(A, A, REGION, TILES) == Placement(Mode.FULLSCREEN, REGION)
    assert modes.placement(B, A, REGION, TILES) == Placement.hidden()


def test_set_full_off_gives_the_region_back() -> None:
    modes = FrameModes()
    modes.toggle_full()
    modes.set_full(on=False)
    assert modes.is_full is False


def test_a_frame_is_free_while_tiling_is_off() -> None:
    modes = FrameModes()
    modes.set_tiling(on=False)
    assert modes.placement(A, A, REGION, TILES) == Placement.free()


def test_tiling_is_on_until_turned_off() -> None:
    modes = FrameModes()
    assert modes.is_tiling is True
    modes.set_tiling(on=False)
    assert modes.is_tiling is False


def test_a_frame_floated_by_default_is_free_to_open_at_its_own_size() -> None:
    modes = FrameModes()
    frame = HubScopedKey(HubId.stub(), "panel")
    modes.float_by_default(frame)
    placement = modes.placement(frame, None, Rect(0, 0, 1000, 600), {})
    assert placement.mode is Mode.FREE
