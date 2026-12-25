"""Gaps -- the spacing between tiles and around the tiled region."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Self

from punt_lux.display.theme.scale import Scale
from punt_lux.wire.model.geometry import Rect

__all__ = ["Gaps"]


@dataclass(frozen=True, slots=True)
class Gaps:
    """Tile spacing: between neighbours, and from the region's edges.

    ``side`` parts tiles left and right, ``stacked`` one above the other: the
    lower tile's name sits on its top border and needs the room.
    """

    side: float
    stacked: float
    edge: float  # left, right and bottom
    top: float

    @classmethod
    def minimal(cls) -> Self:
        """Return the minimal look's spacing."""
        return cls(side=8.0, stacked=13.0, edge=10.0, top=15.0)

    @classmethod
    def none(cls) -> Self:
        """Return no spacing: tiles fill the region exactly."""
        return cls(side=0.0, stacked=0.0, edge=0.0, top=0.0)

    def scaled(self) -> Gaps:
        """Return these gaps at the worn scale."""
        return Gaps(
            Scale.px(self.side),
            Scale.px(self.stacked),
            Scale.px(self.edge),
            Scale.px(self.top),
        )

    def inset(self, region: Rect) -> Rect:
        """Return ``region`` shrunk by the gaps at its edges."""
        return Rect(
            region.x + self.edge,
            region.y + self.top,
            max(region.width - 2.0 * self.edge, 0.0),
            max(region.height - self.top - self.edge, 0.0),
        )
