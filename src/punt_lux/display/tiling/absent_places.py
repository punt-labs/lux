"""AbsentPlaces -- the places kept for frames that are not here, oldest first."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.display.tiling.layout_snapshot import AbsentPlace
    from punt_lux.display.tiling.place_key import PlaceKey

__all__ = ["AbsentPlaces"]


@final
class AbsentPlaces:
    """Keep at most ``LIMIT`` places, one per name; the oldest goes first."""

    LIMIT: ClassVar[int] = 64

    _places: dict[PlaceKey, AbsentPlace]  # insertion order is age
    __slots__ = ("_places",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._places = {}
        return self

    def __contains__(self, place: object) -> bool:
        return place in self._places

    def __iter__(self) -> Iterator[AbsentPlace]:
        """Iterate over a snapshot, oldest first."""
        return iter(list(self._places.values()))

    def keep(self, absent: AbsentPlace) -> tuple[AbsentPlace, ...]:
        """Keep ``absent``; return the places that had to be given up for it."""
        self._places.pop(absent.place, None)
        self._places[absent.place] = absent
        over = list(self._places)[: max(len(self._places) - self.LIMIT, 0)]
        return tuple(self._places.pop(place) for place in over)

    def take(self, place: PlaceKey) -> AbsentPlace:
        """Return and stop keeping ``place``.

        Raises:
            KeyError: no place is kept under that name.
        """
        return self._places.pop(place)

    def drop(self, place: PlaceKey) -> None:
        """Stop keeping ``place``, if it is kept."""
        self._places.pop(place, None)
