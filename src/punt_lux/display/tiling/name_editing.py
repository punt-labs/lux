"""NameEditing -- the one name field open at a time, a Room's or a terminal's."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.tiling.room_naming import RoomNaming
from punt_lux.display.tiling.terminal_naming import TerminalNaming

if TYPE_CHECKING:
    from punt_lux.display.tiling.frame_port import FramePort
    from punt_lux.display.tiling.rooms import Rooms
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["NameEditing"]


@final
class NameEditing:
    """Answer for both fields, so opening one closes the other."""

    _room: RoomNaming
    _terminal: TerminalNaming
    __slots__ = ("_room", "_terminal")

    def __new__(cls, rooms: Rooms, port: FramePort) -> Self:
        self = super().__new__(cls)
        self._room = RoomNaming(rooms)
        self._terminal = TerminalNaming(port)
        return self

    @property
    def room(self) -> RoomNaming:
        """Return the naming of the Room on screen."""
        return self._room

    @property
    def terminal(self) -> TerminalNaming:
        """Return the renaming of a terminal."""
        return self._terminal

    @property
    def is_naming(self) -> bool:
        """Return whether a name field is open."""
        return self._room.is_naming or self._terminal.is_naming

    def open_room_field(self) -> None:
        """Open the Room's field, closing a terminal's."""
        self._terminal.cancel_name()
        self._room.open_field()

    def open_terminal_field(
        self,
        frame: HubScopedKey | None,  # PY-TS-14 OK: an empty Room selects nothing
    ) -> None:
        """Open ``frame``'s field, closing the Room's."""
        self._room.cancel_name()
        self._terminal.open_field(frame)

    def cancel_name(self) -> None:
        """Close whichever field is open, keeping the name as it was."""
        self._room.cancel_name()
        self._terminal.cancel_name()
