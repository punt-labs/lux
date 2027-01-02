"""NeighbourSteps -- the focus and swap chords, which act on the tile beside."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.tiling.direction import Direction
from punt_lux.display.tiling.tile_action import TileAction

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.tiling.focus_ring import FocusRing
    from punt_lux.display.tiling.rooms import Rooms
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["NeighbourSteps"]


@final
class NeighbourSteps:
    """Move the selection, or the selected tile, toward a neighbouring tile."""

    _FOCUS: ClassVar[dict[TileAction, Direction]] = {
        TileAction.FOCUS_LEFT: Direction.LEFT,
        TileAction.FOCUS_UP: Direction.UP,
        TileAction.FOCUS_RIGHT: Direction.RIGHT,
        TileAction.FOCUS_DOWN: Direction.DOWN,
    }
    _SWAP: ClassVar[dict[TileAction, Direction]] = {
        TileAction.SWAP_LEFT: Direction.LEFT,
        TileAction.SWAP_UP: Direction.UP,
        TileAction.SWAP_RIGHT: Direction.RIGHT,
        TileAction.SWAP_DOWN: Direction.DOWN,
    }

    _rooms: Rooms
    _ring: FocusRing
    __slots__ = ("_ring", "_rooms")

    def __new__(cls, rooms: Rooms, ring: FocusRing) -> Self:
        self = super().__new__(cls)
        self._rooms = rooms
        self._ring = ring
        return self

    def handles(self, action: TileAction) -> bool:
        """Return whether ``action`` is a focus or swap chord."""
        return action in self._FOCUS or action in self._SWAP

    def take(
        self,
        frame: HubScopedKey,
        action: TileAction,
        select: Callable[[HubScopedKey], None],
    ) -> None:
        """Carry out ``action`` from ``frame``; nothing happens at an edge.

        Raises:
            KeyError: ``action`` is neither a focus nor a swap chord.
        """
        direction = self._FOCUS.get(action) or self._SWAP[action]
        area = self._rooms.current.area
        if frame not in area:
            return
        if not (near := area.neighbours(frame, direction)):
            return
        target = self._ring.most_recent(near)
        if action in self._FOCUS:
            select(target)
        else:
            area.swap(frame, target)
