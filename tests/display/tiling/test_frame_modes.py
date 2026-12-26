"""FrameModes: the tiling switch, and placement in a Room."""

from __future__ import annotations

from punt_lux.display.tiling.frame_modes import FrameModes
from punt_lux.display.tiling.placement import Mode, Placement
from punt_lux.display.tiling.room import Room
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

REGION = Rect(0, 0, 1000, 600)
A = HubScopedKey(HubId.stub(), "a")
B = HubScopedKey(HubId.stub(), "b")


def room(*, full: bool = False) -> Room:
    made = Room(1)
    made.area.fit(REGION)
    made.area.insert(A, ())
    made.area.insert(B, (A,))
    if full:
        made.area.toggle_full()
    return made


ROOM = room()


def test_a_frame_is_tiled_by_default() -> None:
    placed = FrameModes(set()).placement(A, A, ROOM)
    assert placed == Placement(Mode.TILED, ROOM.area.rects[A])


def test_a_floating_frame_is_free_to_open_at_its_content_size() -> None:
    assert FrameModes({A}).placement(A, A, ROOM) == Placement.free()


def test_floating_is_read_when_the_frame_is_placed() -> None:
    floating: set[HubScopedKey] = set()
    modes = FrameModes(floating)
    floating.add(A)
    assert modes.placement(A, A, ROOM).mode is Mode.FREE


def test_full_screen_fills_the_selected_frame_and_hides_the_rest() -> None:
    modes, full = FrameModes(set()), room(full=True)
    assert modes.placement(A, A, full) == Placement(Mode.FULLSCREEN, REGION)
    assert modes.placement(B, A, full) == Placement.hidden()


def test_a_frame_is_free_while_tiling_is_off() -> None:
    modes = FrameModes(set())
    modes.set_tiling(on=False)
    assert modes.placement(A, A, ROOM) == Placement.free()


def test_tiling_is_on_until_turned_off() -> None:
    modes = FrameModes(set())
    assert modes.is_tiling is True
    modes.set_tiling(on=False)
    assert modes.is_tiling is False
