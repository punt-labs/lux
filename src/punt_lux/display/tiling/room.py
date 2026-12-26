"""Room -- one screenful of tiles, and whether one of its frames fills it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final
from uuid import uuid4

from punt_lux.display.tiling.layout_snapshot import SavedRoom
from punt_lux.display.tiling.placement import Mode, Placement
from punt_lux.display.tiling.tiled_area import TiledArea

if TYPE_CHECKING:
    from punt_lux.display.tiling.gaps import Gaps
    from punt_lux.display.tiling.place_key import PlaceKey
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["Room", "RoomEntry"]


@dataclass(frozen=True, slots=True)
class RoomEntry:
    """What a list of Rooms says about one of them."""

    number: int
    is_current: bool
    has_frames: bool


@final
class Room:
    """Own one Room's id, number, tiles and full-screen flag.

    The full-screen frame is the Room's selected one, which the caller knows.
    """

    _id: str
    _number: int
    _area: TiledArea
    _is_full: bool
    __slots__ = ("_area", "_id", "_is_full", "_number")

    def __new__(
        cls,
        number: int,
        gaps: Gaps | None = None,  # PY-TS-14 OK: None is the minimal spacing
        ident: str = "",  # a saved Room's; a new one gets its own
    ) -> Self:
        self = super().__new__(cls)
        self._id = ident or uuid4().hex
        self._number = number
        self._area = TiledArea(gaps)
        self._is_full = False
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
        return room

    def placement(
        self,
        frame: HubScopedKey,
        selected: HubScopedKey | None,  # PY-TS-14 OK: no frame is selected
    ) -> Placement:
        """Return where ``frame``, a frame of this Room that does not float, goes.

        In full screen the selected frame fills the region and hides the rest,
        floating frames included.
        """
        if not self._is_full:
            return Placement(Mode.TILED, self._area.rects[frame])
        if frame == selected:
            return Placement(Mode.FULLSCREEN, self._area.region)
        return Placement.hidden()

    def saved(self, selected: tuple[PlaceKey, ...]) -> SavedRoom:
        """Return the Room as the layout file holds it, with ``selected``."""
        return SavedRoom(self._id, self._number, selected, self._area.to_wire())

    @property
    def id(self) -> str:
        """Return the Room's permanent id; a Room made again gets another."""
        return self._id

    @property
    def number(self) -> int:
        """Return the number the Room's chip and key carry."""
        return self._number

    @property
    def area(self) -> TiledArea:
        """Return the Room's tiles."""
        return self._area

    @property
    def is_full(self) -> bool:
        """Return whether the Room's selected frame fills the region."""
        return self._is_full

    def set_full(self, *, on: bool) -> None:
        """Make the selected frame fill the region, or give the region back."""
        self._is_full = on
