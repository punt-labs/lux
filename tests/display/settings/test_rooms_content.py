"""Which saved windows would open hidden behind another."""

from __future__ import annotations

from punt_lux.display.settings.rooms_content import RoomsContent
from punt_lux.display.tiling.layout_snapshot import (
    AbsentPlace,
    LayoutSnapshot,
    SavedRoom,
)
from punt_lux.display.tiling.place_key import PlaceKey
from punt_lux.wire.model.geometry import Rect

_FIRST, _SECOND = PlaceKey("host", "first"), PlaceKey("host", "second")
_RECT = Rect(470.0, 495.0, 530.0, 275.0)


def _content(second_room: str, second_rect: Rect) -> RoomsContent:
    rooms = tuple(SavedRoom(f"r{n}", n, (), None) for n in (1, 2))
    places = (
        AbsentPlace(_FIRST, "floating", "r1"),
        AbsentPlace(_SECOND, "floating", second_room),
    )
    windows = {_FIRST: _RECT, _SECOND: second_rect}
    return RoomsContent(LayoutSnapshot(1, rooms, places), windows)


def test_the_older_of_two_frames_at_one_rect_is_covered() -> None:
    assert _content("r1", _RECT).covered == {_FIRST}


def test_frames_at_one_rect_in_two_rooms_cover_neither() -> None:
    assert _content("r2", _RECT).covered == frozenset()


def test_frames_that_overlap_in_part_cover_neither() -> None:
    aside = Rect(_RECT.x + 30.0, _RECT.y, _RECT.width, _RECT.height)
    assert _content("r1", aside).covered == frozenset()


def test_a_minimized_frame_and_one_in_a_room_at_one_rect_do_cover() -> None:
    content = _content("r1", _RECT)
    places = (
        content.layout.places[0],
        AbsentPlace(_SECOND, "docked", "", floated=True),
    )
    layout = LayoutSnapshot(1, content.layout.rooms, places)
    assert RoomsContent(layout, content.windows).covered == {_FIRST}
    newest_first = dict(reversed(content.windows.items()))
    assert RoomsContent(layout, newest_first).covered == {_SECOND}
