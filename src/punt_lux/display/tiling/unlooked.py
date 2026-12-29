"""Unlooked -- the frames waiting for the person to look at them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["Unlooked"]


@final
class Unlooked:
    """Own which frames carry a dot, wherever each of them is.

    A frame keeps its dot through a move to the dock and back off the screen;
    only the person looking at it, or its being closed, takes the dot away.
    """

    _frames: set[HubScopedKey]
    __slots__ = ("_frames",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._frames = set()
        return self

    def __contains__(self, frame: object) -> bool:
        return frame in self._frames

    def __iter__(self) -> Iterator[HubScopedKey]:
        return iter(self._frames)

    def __len__(self) -> int:
        return len(self._frames)

    def mark(self, frame: HubScopedKey) -> None:
        """Say that ``frame`` is waiting to be looked at."""
        self._frames.add(frame)

    def undocked(self, frames: Iterable[HubScopedKey]) -> None:
        """Say that the person took ``frames`` out of the dock."""
        self._frames.difference_update(frames)

    def looked(self, frame: HubScopedKey) -> None:
        """Say that ``frame`` needs no dot: looked at, or gone for good."""
        self._frames.discard(frame)
