"""Rooms -- the Rooms by number, the current one, and which Room holds each frame."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.tiling.layout_snapshot import SavedRoom
from punt_lux.display.tiling.room import Room, RoomEntry
from punt_lux.wire.model.geometry import Rect

if TYPE_CHECKING:
    from punt_lux.display.tiling.gaps import Gaps
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["Rooms"]


@final
class Rooms:
    """Own the Rooms, made on demand, and each frame's Room.

    The first ``DEFAULT_COUNT`` Rooms are always there. Any other is listed while
    it is current or holds a frame, and kept, unlisted, while it is named to
    :meth:`hold`. A docked frame is in no Room.
    """

    DEFAULT_COUNT: ClassVar[int] = 4
    MAX_COUNT: ClassVar[int] = SavedRoom.MAX_NUMBER

    _gaps: Gaps | None  # PY-TS-14 OK: None is the minimal spacing
    _region: Rect
    _rooms: dict[int, Room]
    _current: Room
    _homes: dict[HubScopedKey, Room]
    _held: frozenset[str]  # ids of the Rooms to keep while they are empty
    __slots__ = ("_current", "_gaps", "_held", "_homes", "_region", "_rooms")

    def __new__(
        cls,
        gaps: Gaps | None = None,  # PY-TS-14 OK: None is the minimal spacing
    ) -> Self:
        self = super().__new__(cls)
        self._gaps = gaps
        self._region = Rect(0.0, 0.0, 0.0, 0.0)
        self._rooms = {
            number: Room(number, gaps) for number in range(1, cls.DEFAULT_COUNT + 1)
        }
        self._current = self._rooms[1]
        self._homes = {}
        self._held = frozenset()
        return self

    def __contains__(self, frame: object) -> bool:
        return frame in self._homes

    @property
    def current(self) -> Room:
        """Return the Room on screen."""
        return self._current

    def all(self) -> tuple[Room, ...]:
        """Return every Room kept, listed or not, by number."""
        return tuple(room for _, room in sorted(self._rooms.items()))

    def by_id(self, ident: str) -> Room:
        """Return the Room with ``ident``.

        Raises:
            KeyError: no Room has it.
        """
        return {room.id: room for room in self._rooms.values()}[ident]

    def adopt(self, saved: SavedRoom) -> Room:
        """Take up a saved Room, replacing whatever has its number.

        Raises:
            ValueError: no Room has that number, or its tiles are not a tree.
        """
        self._require_number(saved.number)
        room = Room.from_saved(saved, self._gaps)
        room.area.fit(self._region)
        if self._current.number == saved.number:
            self._current = room
        self._rooms[saved.number] = room
        return room

    def hold(self, idents: frozenset[str]) -> None:
        """Name the Rooms to keep while they are empty."""
        self._held = idents

    def holding(self, frame: HubScopedKey) -> Room:
        """Return the Room that holds ``frame``.

        Raises:
            KeyError: no Room holds it, as for a docked frame.
        """
        return self._homes[frame]

    def shows(self, frame: HubScopedKey) -> bool:
        """Return whether ``frame`` is in the Room on screen."""
        return self._homes.get(frame) is self._current

    def room(self, number: int) -> Room:
        """Return Room ``number``, making it when it is not there yet.

        Raises:
            ValueError: no Room has that number.
        """
        self._require_number(number)
        if number not in self._rooms:
            self._rooms[number] = room = Room(number, self._gaps)
            room.area.fit(self._region)
        return self._rooms[number]

    def fit(self, region: Rect) -> None:
        """Lay every Room's tiles out over ``region``."""
        self._region = region
        for room in self._rooms.values():
            room.area.fit(region)

    def admit(self, frame: HubScopedKey, room: Room) -> None:
        """Put an arriving ``frame`` in ``room``."""
        self._homes[frame] = room

    def move(self, frame: HubScopedKey, room: Room) -> None:
        """Give ``frame`` to ``room``."""
        self._homes[frame] = room
        self._drop_empty()

    def forget(self, frame: HubScopedKey) -> None:
        """Take ``frame`` out of its Room, as it leaves the screen."""
        self._homes.pop(frame, None)
        self._drop_empty()

    def switch(self, number: int) -> None:
        """Put Room ``number`` on screen.

        Raises:
            ValueError: no Room has that number.
        """
        self._current = self.room(number)
        self._drop_empty()

    def entries(self) -> tuple[RoomEntry, ...]:
        """Return the Rooms that are there, by number."""
        occupied = set(self._homes.values())
        return tuple(
            RoomEntry(n, room is self._current, room in occupied)
            for n, room in sorted(self._rooms.items())
            if n <= self.DEFAULT_COUNT or room in occupied or room is self._current
        )

    def _drop_empty(self) -> None:
        """Drop each Room past the default ones that is empty and not on screen."""
        kept = {*self._homes.values(), self._current}
        self._rooms = {
            number: room
            for number, room in self._rooms.items()
            if number <= self.DEFAULT_COUNT or room in kept or room.id in self._held
        }

    @classmethod
    def _require_number(cls, number: int) -> None:
        if not 1 <= number <= cls.MAX_COUNT:
            msg = f"no room {number}; rooms are 1 to {cls.MAX_COUNT}"
            raise ValueError(msg)
