"""TrailingRoom -- the height of what is stacked after a picture."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from punt_lux.display.geometry import GeometrySnapshot

__all__ = ["TrailingRoom"]


@dataclass(frozen=True, slots=True)
class TrailingRoom:
    """Measure what follows a picture from where the last frame painted it.

    Each level is one run of stacked siblings, so what stands beside the picture
    in another column is never counted.
    """

    _levels: tuple[frozenset[str], ...]

    def __bool__(self) -> bool:
        """Return whether anything follows the picture."""
        return bool(self._levels)

    def height(self, painted: GeometrySnapshot, scene_id: str, spacing: float) -> float:
        """Return the height to leave: each painted level and the gap above it."""
        total = 0.0
        for ids in self._levels:
            rects = [
                geometry.rect
                for ident in ids
                if (geometry := painted.element_for(scene_id, ident)) is not None
            ]
            if rects:
                top = min(rect.y for rect in rects)
                total += max(rect.y + rect.height for rect in rects) - top + spacing
        return total
