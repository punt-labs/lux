"""Rooms -- the Rooms by number, the current one, and which Room holds each frame."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.tiling.room import Room, RoomEntry
from punt_lux.wire.model.geometry import Rect

if TYPE_CHECKING:
    from punt_lux.display.tiling.gaps import Gaps
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["Rooms"]


@final
class Rooms:
    """Own the Rooms, made on demand, and each frame's Room.

    The first ``DEFAULT_COUNT`` Rooms are always there. Any other is there while
    it is current or holds a frame. A docked frame is in no Room.
    """

    DEFAULT_COUNT: ClassVar[int] = 4
    MAX_COUNT: ClassVar[int] = 10

    _gaps: Gaps | None  # PY-TS-14 OK: None is the minimal spacing
    _region: Rect
    _rooms: dict[int, Room]
    _current: Room
    _homes: dict[HubScopedKey, Room]
    __slots__ = ("_current", "_gaps", "_homes", "_region", "_rooms")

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
        return self

    def __contains__(self, frame: object) -> bool:
        return frame in self._homes

    @property
    def current(self) -> Room:
        """Return the Room on screen."""
        return self._current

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
        if not 1 <= number <= self.MAX_COUNT:
            msg = f"no room {number}; rooms are 1 to {self.MAX_COUNT}"
            raise ValueError(msg)
        if number not in self._rooms:
            self._rooms[number] = room = Room(number, self._gaps)
            room.area.fit(self._region)
        return self._rooms[number]

    def fit(self, region: Rect) -> None:
        """Lay every Room's tiles out over ``region``."""
        self._region = region
        for room in self._rooms.values():
            room.area.fit(region)

    def admit(self, frame: HubScopedKey) -> None:
        """Put ``frame`` in the Room on screen."""
        self._homes[frame] = self._current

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
        )

    def offered(self) -> tuple[int, ...]:
        """Return the Rooms there, and the lowest number that has none yet."""
        missing = (n for n in range(1, self.MAX_COUNT + 1) if n not in self._rooms)
        lowest = next(missing, self.MAX_COUNT)
        return tuple(sorted({*self._rooms, lowest}))

    def _drop_empty(self) -> None:
        """Drop each Room past the default ones that is empty and not on screen."""
        kept = {*self._homes.values(), self._current}
        self._rooms = {
            number: room
            for number, room in self._rooms.items()
            if number <= self.DEFAULT_COUNT or room in kept
        }
