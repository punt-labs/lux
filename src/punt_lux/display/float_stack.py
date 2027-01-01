"""FloatStack -- which floating window is in front of which, kept across returns."""

from __future__ import annotations

from itertools import chain
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.tiling.place_key import PlaceKey

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence

    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["FloatStack"]


@final
class FloatStack:
    """Keep the back-to-front order of floating frames, present or away.

    A window on screen is where ImGui has it: a click raises it there, and the
    order kept follows. A window that returns takes the level kept for it, so it
    never covers one that was in front of it. A new one, or one the user picks,
    goes in front. A window gives up its level when it is closed or docked, or
    becomes a tile. Display-local: never sent to the Hub.
    """

    _LIMIT: ClassVar[int] = 128  # levels kept; the backmost goes first

    _order: list[PlaceKey]  # back to front, windows that are away among them
    _standing: frozenset[PlaceKey]  # painted last pass, so ImGui has their level
    _settled: list[PlaceKey]  # as last asked for; painted so, nothing has changed
    __slots__ = ("_order", "_settled", "_standing")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._order = []
        self._standing = frozenset()
        self._settled = []
        return self

    @property
    def order(self) -> tuple[PlaceKey, ...]:
        """Return the kept levels, back to front."""
        return tuple(self._order)

    def restore(self, order: Iterable[PlaceKey]) -> None:
        """Take saved levels; each window returns to its own."""
        self._order = list(dict.fromkeys(order))
        self._standing = frozenset()
        self._settled = []

    def forget(self, frame: HubScopedKey) -> None:
        """Give up the level of ``frame``: it was closed or docked, or is a tile."""
        place = PlaceKey.of(frame)
        if place in self._order:
            self._order.remove(place)
            self._settled = []  # still painted if shown again at once: a new level

    def lift(self, frame: HubScopedKey) -> None:
        """Put ``frame`` in front of every other: the user picked it.

        It counts even when ImGui already has it in front of those on screen,
        for a window that is away may be in front of it here.
        """
        place = PlaceKey.of(frame)
        if place in self._order:
            self._order.remove(place)
            self._order.append(place)
            self._standing -= {place}
            self._settled = []

    def restack(self, painted: Sequence[PlaceKey]) -> list[PlaceKey]:
        """Take in this pass's windows, back to front; return the order they want."""
        if painted == self._settled:
            return self._settled  # every pass but the few that change something
        known = frozenset(self._order)
        standing = self._standing
        self._fold([p for p in painted if p in standing or p not in known])
        self._standing = frozenset(painted)
        del self._order[: -self._LIMIT]
        self._settled = [p for p in self._order if p in self._standing]
        return self._settled

    def _fold(self, seen: Sequence[PlaceKey]) -> None:
        """Make the kept order agree with ``seen``, which ImGui ordered.

        Windows still in their kept order stayed put. From the first that is
        not, the rest rose, and go in front of all.
        """
        level = {place: at for at, place in enumerate(self._order)}
        rose = self._first_risen(seen, level)
        behind, trailing = self._newcomers(seen[:rose], level)
        self._rebuild(behind, [*trailing, *seen[rose:]])

    @staticmethod
    def _first_risen(seen: Sequence[PlaceKey], level: Mapping[PlaceKey, int]) -> int:
        """Return where ``seen`` first leaves the kept order; its length if never."""
        highest = -1
        for index, place in enumerate(seen):
            if (at := level.get(place, highest)) < highest:
                return index
            highest = at
        return len(seen)

    @staticmethod
    def _newcomers(
        stayed: Sequence[PlaceKey], level: Mapping[PlaceKey, int]
    ) -> tuple[dict[PlaceKey, list[PlaceKey]], list[PlaceKey]]:
        """Group the windows with no level yet by the one they are seen behind.

        Those seen behind none of the others are returned apart.
        """
        behind: dict[PlaceKey, list[PlaceKey]] = {}
        waiting: list[PlaceKey] = []
        for place in stayed:
            if place in level:
                behind[place], waiting = waiting, []
            else:
                waiting.append(place)
        return behind, waiting

    def _rebuild(
        self,
        behind: Mapping[PlaceKey, Sequence[PlaceKey]],
        front: Sequence[PlaceKey],
    ) -> None:
        """Order the levels again: ``front`` in front, newcomers where seen."""
        moved = {*front, *chain.from_iterable(behind.values())}
        self._order = [
            *chain.from_iterable(
                (*behind.get(place, ()), place)
                for place in self._order
                if place not in moved
            ),
            *front,
        ]
