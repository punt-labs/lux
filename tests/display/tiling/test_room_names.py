"""A Room's name: its limit, what it keeps listed, the file, and the field."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from punt_lux.display.tiling.gaps import Gaps
from punt_lux.display.tiling.layout_snapshot import LayoutSnapshot
from punt_lux.display.tiling.room import Room
from punt_lux.display.tiling.room_name import RoomName
from punt_lux.display.tiling.tile_action import (
    MoveToRoom,
    NameRoom,
    SwitchRoom,
    TileAction,
)
from tests.display.tiling.test_saved_places import A, B, layout_of, restarted

if TYPE_CHECKING:
    from punt_lux.display.tiling.tile_action import LayoutAction
    from punt_lux.display.tiling.tile_layout import TileLayout


def named(layout: TileLayout, number: int, name: str) -> None:
    layout.apply(SwitchRoom(number))
    layout.rooms.current.rename(name)


def names(layout: TileLayout) -> dict[int, str]:
    return {entry.number: entry.name for entry in layout.rooms.entries()}


@pytest.mark.parametrize(
    ("typed", "kept"),
    [
        ("Deploys", "Deploys"),
        ("  Deploys \t", "Deploys"),
        ("x" * 30, "x" * 24),
        ("Production incident review", "Production incident revi"),
        ("a" * 23 + " b", "a" * 23),
        ("   ", ""),
    ],
)
def test_a_room_trims_and_limits_its_name(typed: str, kept: str) -> None:
    room = Room(1, Gaps.none())

    room.rename(typed)

    assert room.name == kept


def test_a_named_room_past_the_fourth_stays_when_empty_and_left() -> None:
    layout = layout_of(A)
    named(layout, 7, "Deploys")

    layout.apply(SwitchRoom(1))

    assert names(layout)[7] == "Deploys"


def test_removing_the_name_lets_an_empty_room_go() -> None:
    layout = layout_of(A)
    named(layout, 7, "Deploys")
    layout.rooms.current.rename("")

    layout.apply(SwitchRoom(1))

    assert 7 not in names(layout)


def test_a_name_survives_a_restart() -> None:
    layout = layout_of(A)
    named(layout, 7, "Deploys")
    layout.apply(SwitchRoom(1))

    assert names(restarted(layout))[7] == "Deploys"


def test_a_saved_room_without_a_name_loads_unnamed() -> None:
    saved = layout_of(A).snapshot().to_dict()
    for room in saved["rooms"]:  # type: ignore[attr-defined]
        del room["name"]

    rooms = LayoutSnapshot.from_dict(saved).rooms

    assert [room.name for room in rooms] == [RoomName()] * len(rooms)
    assert rooms


def test_a_name_that_is_not_text_is_refused() -> None:
    saved = layout_of(A).snapshot().to_dict()
    saved["rooms"][0]["name"] = 3  # type: ignore[index]

    with pytest.raises(ValueError, match="not a room's name"):
        LayoutSnapshot.from_dict(saved)


def test_name_room_opens_a_field_holding_the_current_name() -> None:
    layout = layout_of(A)
    layout.rooms.current.rename("Deploys")

    layout.apply(NameRoom())

    assert layout.editing.room.name_field is not None
    assert layout.editing.room.name_field.text == "Deploys"


def test_name_room_again_keeps_the_open_field() -> None:
    layout = layout_of(A)
    layout.apply(NameRoom())
    field = layout.editing.room.name_field

    layout.apply(NameRoom())

    assert layout.editing.room.name_field is field


@pytest.mark.parametrize(
    "action", [SwitchRoom(2), MoveToRoom(2), TileAction.FOCUS_LEFT]
)
def test_another_action_cancels_the_field_and_still_happens(
    action: LayoutAction,
) -> None:
    layout = layout_of(A, B)
    layout.select(B)
    layout.apply(NameRoom())

    layout.apply(action)

    assert layout.editing.room.name_field is None
    assert (layout.rooms.current.number, layout.selected) != (1, B)


def test_visiting_a_frame_cancels_the_field() -> None:
    layout = layout_of(A, B)
    layout.apply(NameRoom())

    layout.visit(A)

    assert layout.editing.room.name_field is None


def test_the_pointer_selects_nothing_while_the_field_is_open() -> None:
    layout = layout_of(A, B)
    layout.select(A)
    layout.apply(NameRoom())

    layout.pointer_over(B, moved=True, button_held=False, popup_open=False)
    layout.pointer_over(B, moved=True, button_held=False, popup_open=False)

    assert layout.selected == A


def test_an_edit_in_progress_is_not_settled() -> None:
    layout = layout_of(A)
    layout.apply(NameRoom())

    layout.editing.room.settle_name()

    assert layout.editing.room.name_field is not None
