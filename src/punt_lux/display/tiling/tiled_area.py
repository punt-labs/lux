"""TiledArea -- the tiles laid out over a region, and each tile's rect."""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.tiling.gaps import Gaps
from punt_lux.display.tiling.split_tree import SplitTree
from punt_lux.wire.model.geometry import Rect

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from punt_lux.display.tiling.direction import Direction
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["TiledArea"]


@final
class TiledArea:
    """Own the split tree, the gaps, the region and the rects they give.

    Every change to the tiles or the region brings the rects up to date.
    """

    _gaps: Gaps
    _tree: SplitTree
    _region: Rect
    _rects: dict[HubScopedKey, Rect]
    __slots__ = ("_gaps", "_rects", "_region", "_tree")

    def __new__(
        cls,
        gaps: Gaps | None = None,  # PY-TS-14 OK: None is the minimal spacing
    ) -> Self:
        self = super().__new__(cls)
        self._gaps = Gaps.minimal() if gaps is None else gaps
        self._tree = SplitTree()
        self._region = Rect(0.0, 0.0, 0.0, 0.0)
        self._rects = {}
        return self

    def __contains__(self, frame: object) -> bool:
        return frame in self._tree

    @property
    def region(self) -> Rect:
        """Return the region the tiles are laid out over."""
        return self._region

    @property
    def rects(self) -> Mapping[HubScopedKey, Rect]:
        """Return each tile's rect."""
        return MappingProxyType(self._rects)

    def fit(self, region: Rect) -> None:
        """Lay the tiles out over ``region``."""
        self._region = region
        self._refit()

    def insert(self, new: HubScopedKey, recent: Sequence[HubScopedKey]) -> None:
        """Tile ``new`` by splitting the first tiled frame in ``recent``.

        With nothing else tiled, ``new`` takes the whole area.

        Raises:
            ValueError: ``new`` is already tiled, or other frames are tiled and
                none of them is in ``recent``.
        """
        target = next((f for f in recent if f != new and f in self._tree), new)
        self._tree.insert(target, new, self._region, self._gaps)
        self._refit()

    def remove(self, frame: HubScopedKey) -> None:
        """Take ``frame`` out; its sibling takes the space. Unknown is a no-op."""
        self._tree.remove(frame)
        self._refit()

    def swap(self, a: HubScopedKey, b: HubScopedKey) -> None:
        """Exchange the places of two tiles.

        Raises:
            ValueError: either frame is not tiled.
        """
        self._tree.swap(a, b)
        self._refit()

    def toggle_split(self, frame: HubScopedKey) -> None:
        """Flip the orientation of the split directly above ``frame``."""
        self._tree.toggle_split(frame)
        self._refit()

    def neighbours(
        self, frame: HubScopedKey, direction: Direction
    ) -> tuple[HubScopedKey, ...]:
        """Return the nearest tiles from ``frame`` toward ``direction``."""
        return self._tree.neighbours(frame, direction, self._region, self._gaps)

    def _refit(self) -> None:
        self._rects = self._tree.rects(self._region, self._gaps)
