"""Room -- one screenful of tiles, and whether one of its frames fills it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.tiling.tiled_area import TiledArea

if TYPE_CHECKING:
    from punt_lux.display.tiling.gaps import Gaps

__all__ = ["Room", "RoomEntry"]


@dataclass(frozen=True, slots=True)
class RoomEntry:
    """What a list of Rooms says about one of them."""

    number: int
    is_current: bool
    has_frames: bool


@final
class Room:
    """Own one Room's number, tiles and full-screen flag.

    The full-screen frame is the Room's selected one, which the caller knows.
    """

    _number: int
    _area: TiledArea
    _is_full: bool
    __slots__ = ("_area", "_is_full", "_number")

    def __new__(
        cls,
        number: int,
        gaps: Gaps | None = None,  # PY-TS-14 OK: None is the minimal spacing
    ) -> Self:
        self = super().__new__(cls)
        self._number = number
        self._area = TiledArea(gaps)
        self._is_full = False
        return self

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
