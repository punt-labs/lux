"""RoomNaming: what opens, settles and cancels the name field."""

from __future__ import annotations

from punt_lux.display.tiling.gaps import Gaps
from punt_lux.display.tiling.room_naming import RoomNaming
from punt_lux.display.tiling.rooms import Rooms


def naming(name: str = "") -> RoomNaming:
    rooms = Rooms(Gaps.none())
    rooms.current.rename(name)
    return RoomNaming(rooms)


def test_no_field_is_open_at_first() -> None:
    assert not naming().is_naming


def test_opening_holds_the_current_name() -> None:
    opened = naming("Deploys")

    opened.open_field()

    assert opened.name_field is not None
    assert opened.name_field.text == "Deploys"


def test_opening_again_keeps_the_open_field() -> None:
    opened = naming()
    opened.open_field()
    field = opened.name_field

    opened.open_field()

    assert opened.name_field is field


def test_a_field_still_being_edited_stays() -> None:
    opened = naming()
    opened.open_field()

    opened.settle_name()

    assert opened.is_naming


def test_cancelling_closes_the_field() -> None:
    opened = naming()
    opened.open_field()

    opened.cancel_name()

    assert not opened.is_naming
