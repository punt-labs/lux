"""FloatingFrames -- which frames float, on screen and in the dock."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Container, Iterator, Sequence

    from punt_lux.display.tiling.rooms import Rooms
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["FloatingFrames"]


@final
class FloatingFrames:
    """Own which frames float, and whether each docked frame did.

    Membership, length and iteration cover the frames floating on screen.
    """

    _floating: set[HubScopedKey]
    _shelved: dict[HubScopedKey, bool]  # docked frames: did each float?
    __slots__ = ("_floating", "_shelved")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._floating = set()
        self._shelved = {}
        return self

    def __contains__(self, frame: object) -> bool:
        return frame in self._floating

    def __len__(self) -> int:
        return len(self._floating)

    def __iter__(self) -> Iterator[HubScopedKey]:
        """Iterate over a snapshot, so frames may be tiled during the loop."""
        return iter(list(self._floating))

    def tile_current(self, rooms: Rooms, history: Sequence[HubScopedKey]) -> None:
        """Retile this Room's floating frames without touching other Rooms."""
        area = rooms.current.area
        area.end_full()
        for frame in self:
            if rooms.shows(frame):
                self._floating.remove(frame)
                area.insert(frame, history)

    def toggle(self, frame: HubScopedKey) -> bool:
        """Float ``frame``, or tile it again; return whether it floats now."""
        if frame in self._floating:
            self._floating.remove(frame)
            return False
        self._floating.add(frame)
        return True

    def admit(self, frame: HubScopedKey, *, floats_by_default: bool) -> bool:
        """Take in an arriving ``frame``; return whether it floats.

        A frame back from the dock floats as it did; a new one as declared.
        """
        if self._shelved.pop(frame, floats_by_default):
            self._floating.add(frame)
        return frame in self._floating

    def add(self, frame: HubScopedKey) -> None:
        """Float ``frame``."""
        self._floating.add(frame)

    def shelve_as(self, frame: HubScopedKey, *, floated: bool) -> None:
        """Set ``frame`` aside for the dock as one that did or did not float."""
        self._shelved[frame] = floated
        self._floating.discard(frame)

    def shelved_floating(self, frame: HubScopedKey) -> bool:
        """Return whether the docked ``frame`` floated before it was docked."""
        return self._shelved.get(frame, False)

    def forget_shelved(self, frame: HubScopedKey) -> None:
        """Discard the closed window's floating preference before a new showing."""
        self._shelved.pop(frame, None)

    def shelve(self, frame: HubScopedKey) -> None:
        """Set ``frame`` aside for the dock, keeping whether it floated."""
        self._shelved[frame] = frame in self._floating
        self._floating.discard(frame)

    def keep_shelved(self, docked: Container[HubScopedKey]) -> None:
        """Forget each shelved frame that is no longer in the dock."""
        self._shelved = {f: v for f, v in self._shelved.items() if f in docked}

    def forget(self, frame: HubScopedKey) -> None:
        """Stop floating ``frame`` when it leaves the screen."""
        self._floating.discard(frame)
