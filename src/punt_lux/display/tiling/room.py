"""Room -- one screenful of tiles, and who it is."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Self, final
from uuid import uuid4

from punt_lux.display.tiling.layout_snapshot import SavedRoom
from punt_lux.display.tiling.room_name import RoomName
from punt_lux.display.tiling.tiled_area import TiledArea

if TYPE_CHECKING:
    from punt_lux.display.tiling.gaps import Gaps
    from punt_lux.display.tiling.place_key import PlaceKey

__all__ = ["Room", "RoomEntry"]


@dataclass(frozen=True, slots=True)
class RoomEntry:
    """What a list of Rooms says about one of them."""

    number: int
    is_current: bool
    has_frames: bool
    name: str = ""
    is_marked: bool = False  # a frame opened here that has not been seen


@final
class Room:
    """Own one Room's id, number, name and tiles."""

    DEFAULT_COUNT: ClassVar[int] = 4

    _id: str
    _number: int
    _name: RoomName
    _area: TiledArea
    __slots__ = ("_area", "_id", "_name", "_number")

    def __new__(
        cls,
        number: int,
        gaps: Gaps | None = None,  # PY-TS-14 OK: None is the minimal spacing
        ident: str = "",  # a saved Room's; a new one gets its own
    ) -> Self:
        self = super().__new__(cls)
        self._id = ident or uuid4().hex
        self._number = number
        self._name = RoomName()
        self._area = TiledArea(gaps)
        return self

    @classmethod
    def from_saved(
        cls,
        saved: SavedRoom,
        gaps: Gaps | None = None,  # PY-TS-14 OK: None is the minimal spacing
    ) -> Self:
        """Return the Room ``saved`` describes, every frame in it away.

        Raises:
            ValueError: its tiles are not a saved tree.
        """
        room = cls(saved.number, gaps, saved.id)
        room._area.read(saved.tiles)
        room._name = saved.name
        return room

    @property
    def stays_when_empty(self) -> bool:
        """Return whether it is one of the first Rooms, or has a name."""
        return self._number <= self.DEFAULT_COUNT or bool(self._name)

    def entry(
        self, *, is_current: bool, has_frames: bool, is_marked: bool
    ) -> RoomEntry:
        """Return what a list of Rooms says about it."""
        return RoomEntry(self._number, is_current, has_frames, self.name, is_marked)

    def saved(self, selected: tuple[PlaceKey, ...]) -> SavedRoom:
        """Return the Room as the layout file holds it, with ``selected``."""
        return SavedRoom(
            self._id, self._number, selected, self._area.to_wire(), self._name
        )

    @property
    def id(self) -> str:
        """Return the Room's permanent id; a Room made again gets another."""
        return self._id

    @property
    def number(self) -> int:
        """Return the number the Room's chip and key carry."""
        return self._number

    @property
    def name(self) -> str:
        """Return the name the user gave it; empty for none."""
        return self._name.text

    def rename(self, text: str) -> None:
        """Take ``text`` as the name; empty removes it."""
        self._name = RoomName(text)

    @property
    def area(self) -> TiledArea:
        """Return the Room's tiles."""
        return self._area
