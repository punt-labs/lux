"""LineElement -- the arms a box drawing character runs from its cell's centre.

Light and heavy straight lines, with their corners, tees, crosses and half
lines, are painted from the cell so that two that meet agree in position and
width. The rounded corners are strokes on the same centre lines. Dashes and
diagonals are left to the font.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Self

if TYPE_CHECKING:
    from punt_lux.display.terminal.block_element import Fill

__all__ = ["ARCS", "Arc", "LineElement"]

# A rounded corner to stroke: its column, then the direction its arms run from
# the centre, +1 right or down, -1 left or up.
type Arc = tuple[int, int, int]

ARCS: dict[str, tuple[int, int]] = {
    "\u256d": (1, 1),
    "\u256e": (-1, 1),
    "\u256f": (-1, -1),
    "\u2570": (1, -1),
}


@dataclass(frozen=True, slots=True)
class LineElement:
    """One line character: the weight of each arm (0 none, 1 light, 2 heavy)."""

    _WEIGHTS: ClassVar[dict[str, int]] = {"LIGHT": 1, "HEAVY": 2}
    _ARMS: ClassVar[dict[str, tuple[str, ...]]] = {
        "LEFT": ("left",),
        "RIGHT": ("right",),
        "UP": ("up",),
        "DOWN": ("down",),
        "HORIZONTAL": ("left", "right"),
        "VERTICAL": ("up", "down"),
    }

    left: int = 0
    up: int = 0
    right: int = 0
    down: int = 0

    @classmethod
    def named(cls, glyph: str) -> Self:
        """Read the arms from the character's Unicode name."""
        return cls(**cls.arms(glyph, cls._WEIGHTS))

    @classmethod
    def arms(cls, glyph: str, weights: dict[str, int]) -> dict[str, int]:
        """Return the weight of each arm in ``glyph``'s Unicode name.

        ``weights`` gives the words that name a weight. A clause without a
        weight of its own takes the one before it, as in ``HEAVY DOWN AND RIGHT``.
        """
        clauses = unicodedata.name(glyph).removeprefix("BOX DRAWINGS ").split(" AND ")
        arms: dict[str, int] = {}
        weight = 0
        for clause in clauses:
            words = clause.split()
            weight = next((weights[w] for w in words if w in weights), weight)
            for word in words:
                arms.update(dict.fromkeys(cls._ARMS.get(word, ()), weight))
        return arms

    def fills(self, col: int, count: int) -> list[Fill]:
        """Return the rectangles of ``count`` of this character from ``col``.

        Each arm runs from its cell edge to the centre, and on across the line
        it meets, so a corner is square. A straight horizontal run is one
        rectangle.
        """
        if not (self.up or self.down) and self.left == self.right:
            half = self.left / 2
            return [(col, 0, 0.5, -half, col + count, 0, 0.5, half, 0xFF)]
        return [fill for x in range(col, col + count) for fill in self._cell(x)]

    def _cell(self, col: int) -> list[Fill]:
        return self._level_arms(col) + self._upright_arms(col)

    def _level_arms(self, col: int) -> list[Fill]:
        x = col + 0.5
        fills: list[Fill] = []
        across = max(self.up, self.down) / 2  # half the line to cross, in strokes
        if self.left:
            half = self.left / 2
            fills.append((col, 0, 0.5, -half, x, across, 0.5, half, 0xFF))
        if self.right:
            half = self.right / 2
            fills.append((x, -across, 0.5, -half, col + 1, 0, 0.5, half, 0xFF))
        return fills

    def _upright_arms(self, col: int) -> list[Fill]:
        x = col + 0.5
        along = max(self.left, self.right) / 2  # half the line to cross, in strokes
        fills: list[Fill] = []
        if self.up:
            half = self.up / 2
            fills.append((x, -half, 0, 0, x, half, 0.5, along, 0xFF))
        if self.down:
            half = self.down / 2
            fills.append((x, -half, 0.5, -along, x, half, 1, 0, 0xFF))
        return fills
