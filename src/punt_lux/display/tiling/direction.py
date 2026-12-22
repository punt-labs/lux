"""Direction -- the four ways a tile action can point."""

from __future__ import annotations

from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from punt_lux.wire.model.geometry import Rect

__all__ = ["Direction"]


class Direction(Enum):
    """Left, right, up or down on the Display's screen."""

    LEFT = "left"
    RIGHT = "right"
    UP = "up"
    DOWN = "down"

    @property
    def is_horizontal(self) -> bool:
        """Return whether the direction runs along the x axis."""
        return self in (Direction.LEFT, Direction.RIGHT)

    @property
    def is_forward(self) -> bool:
        """Return whether the direction runs toward larger x or y."""
        return self in (Direction.RIGHT, Direction.DOWN)

    def gap_from(self, here: Rect, other: Rect) -> float:
        """Return how far ``other`` lies past ``here``'s edge in this direction.

        Negative when ``other`` is not wholly that way.
        """
        h0, h1 = self._along(here)
        o0, o1 = self._along(other)
        return o0 - h1 if self.is_forward else h0 - o1

    def overlaps_across(self, here: Rect, other: Rect) -> bool:
        """Return whether the two rects share some extent on the other axis."""
        h0, h1 = self._across(here)
        o0, o1 = self._across(other)
        return o0 < h1 and h0 < o1

    def _along(self, rect: Rect) -> tuple[float, float]:
        if self.is_horizontal:
            return rect.x, rect.x + rect.width
        return rect.y, rect.y + rect.height

    def _across(self, rect: Rect) -> tuple[float, float]:
        if self.is_horizontal:
            return rect.y, rect.y + rect.height
        return rect.x, rect.x + rect.width
