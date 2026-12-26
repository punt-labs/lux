"""The Move to Room submenu: the Rooms the selected frame may be sent to."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.menus.entries import MenuItem
from punt_lux.display.menus.hidden_id import MenuHiddenId
from punt_lux.display.menus.model import Submenu
from punt_lux.display.tiling.rooms import Rooms
from punt_lux.display.tiling.tile_action import MoveToRoom

if TYPE_CHECKING:
    from punt_lux.display.menus.windows_menu import MenuRooms

__all__ = ["MoveToRoomMenu"]


@final
class MoveToRoomMenu:
    """Offer the Rooms listed and the lowest number not listed.

    The current Room is checked and takes no click.
    """

    _rooms: MenuRooms
    __slots__ = ("_rooms",)

    def __new__(cls, rooms: MenuRooms) -> Self:
        self = super().__new__(cls)
        self._rooms = rooms
        return self

    def submenu(self) -> Submenu:
        """Build the submenu from the Rooms as they are now."""
        listed = {entry.number for entry in self._rooms.room_entries()}
        unused = (n for n in range(1, Rooms.MAX_COUNT + 1) if n not in listed)
        offered = sorted({*listed, next(unused, Rooms.MAX_COUNT)})
        names = {entry.number: entry.name for entry in self._rooms.room_entries()}
        items = [self._item(number, names.get(number, "")) for number in offered]
        return Submenu("Move to Room", items)

    def _item(self, number: int, name: str) -> MenuItem:
        is_current = number == self._rooms.current_room
        shown = f"Room {number} \u00b7 {name}" if name else f"Room {number}"
        return MenuItem(
            MenuHiddenId.compose(shown, f"room-{number}"),
            lambda: self._rooms.apply(MoveToRoom(number)),
            checked=is_current,
            enabled=self._rooms.selected is not None and not is_current,
        )
