"""RoomNaming -- the field that names the Room on screen, while it is open."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.theme.name_field import NameField
from punt_lux.display.tiling.room_name import RoomName

if TYPE_CHECKING:
    from punt_lux.display.tiling.rooms import Rooms

__all__ = ["RoomNaming"]


@final
class RoomNaming:
    """Own the open name field, and what opens, settles and cancels it."""

    _rooms: Rooms
    _field: NameField | None  # PY-TS-14 OK: None is no field open
    __slots__ = ("_field", "_rooms")

    def __new__(cls, rooms: Rooms) -> Self:
        self = super().__new__(cls)
        self._rooms = rooms
        self._field = None
        return self

    @property
    # PY-TS-14 OK: None is no field open
    def name_field(self) -> NameField | None:
        """Return the field naming the Room on screen, while it is open."""
        return self._field

    @property
    def is_naming(self) -> bool:
        """Return whether a Room's name is being typed."""
        return self._field is not None

    def open_field(self) -> None:
        """Open a field on the current Room's name; an open one stays."""
        name = self._rooms.current.name
        self._field = self._field or NameField(name, RoomName.LIMIT)

    def settle_name(self) -> None:
        """Close the field once its edit has ended, taking a kept name."""
        field = self._field
        if field is None or field.outcome == "editing":
            return
        if field.outcome == "kept":
            self._rooms.current.rename(field.text)
        self._field = None

    def cancel_name(self) -> None:
        """Close the field, keeping the name as it was."""
        self._field = None
