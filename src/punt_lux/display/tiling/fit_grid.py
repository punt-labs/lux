"""FitGrid -- the equal-cell grid Fit All lays floating frames into."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.wire.model.geometry import Rect

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["FitGrid"]


@final
class FitGrid:
    """Place frames in a roughly square grid of equal cells filling a region.

    Cell floors keep a very small region from producing zero or negative cells; a
    frame may then extend past the region, where ImGui scrolling handles it.
    """

    _MIN_CELL: ClassVar[tuple[float, float]] = (200.0, 150.0)
    _GAP: ClassVar[float] = 4.0

    _region: Rect
    __slots__ = ("_region",)

    def __new__(cls, region: Rect) -> Self:
        self = super().__new__(cls)
        self._region = region
        return self

    def cells(self, frames: Sequence[HubScopedKey]) -> dict[HubScopedKey, Rect]:
        """Return each frame's cell, filled row by row in the order given."""
        n = len(frames)
        if n == 0:
            return {}
        cols = math.ceil(math.sqrt(n))
        rows = math.ceil(n / cols)
        gap = self._GAP
        width = max((self._region.width - gap * (cols + 1)) / cols, self._MIN_CELL[0])
        height = max((self._region.height - gap * (rows + 1)) / rows, self._MIN_CELL[1])
        return {
            frame: Rect(
                self._region.x + gap + (i % cols) * (width + gap),
                self._region.y + gap + (i // cols) * (height + gap),
                width,
                height,
            )
            for i, frame in enumerate(frames)
        }
