"""Gaps -- the spacing between tiles and around the tiled region."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Self

from punt_lux.wire.model.geometry import Rect

__all__ = ["Gaps"]


@dataclass(frozen=True, slots=True)
class Gaps:
    """Tile spacing: ``outer`` from the region edge, ``2 * inner`` between tiles."""

    inner: float
    outer: float

    @classmethod
    def minimal(cls) -> Self:
        """Return the minimal look's spacing: 5 inside, 10 outside."""
        return cls(inner=5.0, outer=10.0)

    @classmethod
    def none(cls) -> Self:
        """Return no spacing: tiles fill the region exactly."""
        return cls(inner=0.0, outer=0.0)

    @property
    def between(self) -> float:
        """Return the distance between two neighbouring tiles."""
        return 2.0 * self.inner

    def inset(self, region: Rect) -> Rect:
        """Return ``region`` shrunk by the outer gap on every side."""
        return Rect(
            region.x + self.outer,
            region.y + self.outer,
            max(region.width - 2.0 * self.outer, 0.0),
            max(region.height - 2.0 * self.outer, 0.0),
        )
