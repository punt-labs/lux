"""BlockElement -- the part of its cell each block character fills.

A font draws U+2580 to U+259F to its own ascent and descent, which do not match
the terminal's cell: the glyphs reach into the rows above and below. These
characters are geometry, so they are painted from the cell instead.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["ELEMENTS", "BlockElement", "Fill"]

# (left, top, right, bottom) in eighths of a cell.
type Eighths = tuple[float, float, float, float]
# A rectangle to paint. Each edge is a place in the grid, in columns or as a
# fraction of the row, plus a distance in line strokes; then its alpha. In order:
# left, left strokes, top, top strokes, right, right strokes, bottom, bottom
# strokes, alpha.
type Fill = tuple[float, float, float, float, float, float, float, float, int]


@dataclass(frozen=True, slots=True)
class BlockElement:
    """One block character: the rectangles it fills and how densely."""

    parts: tuple[Eighths, ...]
    alpha: int = 0xFF

    def fills(self, col: int, count: int) -> list[Fill]:
        """Return the rectangles of ``count`` of this character from ``col``.

        A character repeated across the whole cell width is one rectangle.
        """
        if self._spans_the_width():
            return [self._fill(self.parts[0], col, count)]
        return [
            self._fill(part, x, 1)
            for x in range(col, col + count)
            for part in self.parts
        ]

    def _spans_the_width(self) -> bool:
        return len(self.parts) == 1 and self.parts[0][0::2] == (0, 8)

    def _fill(self, part: Eighths, col: int, ncells: int) -> Fill:
        left, top, right, bottom = part
        return (
            col + left / 8,
            0,
            top / 8,
            0,
            col + ncells - 1 + right / 8,
            0,
            bottom / 8,
            0,
            self.alpha,
        )


_UL: Eighths = (0, 0, 4, 4)
_UR: Eighths = (4, 0, 8, 4)
_LL: Eighths = (0, 4, 4, 8)
_LR: Eighths = (4, 4, 8, 8)
_FULL: Eighths = (0, 0, 8, 8)

_TABLE: dict[str, tuple[tuple[Eighths, ...], int]] = {
    "\u2580": (((0, 0, 8, 4),), 0xFF),  # upper half
    # lower one eighth to lower seven eighths, then the full block
    **{chr(0x2580 + n): (((0, 8 - n, 8, 8),), 0xFF) for n in range(1, 9)},
    # left seven eighths down to left one eighth
    **{chr(0x2590 - n): (((0, 0, n, 8),), 0xFF) for n in range(1, 8)},
    "\u2590": (((4, 0, 8, 8),), 0xFF),  # right half
    "\u2591": ((_FULL,), 0x40),  # light, medium and dark shade
    "\u2592": ((_FULL,), 0x80),
    "\u2593": ((_FULL,), 0xBF),
    "\u2594": (((0, 0, 8, 1),), 0xFF),  # upper one eighth
    "\u2595": (((7, 0, 8, 8),), 0xFF),  # right one eighth
    "\u2596": ((_LL,), 0xFF),
    "\u2597": ((_LR,), 0xFF),
    "\u2598": ((_UL,), 0xFF),
    "\u2599": ((_UL, _LL, _LR), 0xFF),
    "\u259a": ((_UL, _LR), 0xFF),
    "\u259b": ((_UL, _UR, _LL), 0xFF),
    "\u259c": ((_UL, _UR, _LR), 0xFF),
    "\u259d": ((_UR,), 0xFF),
    "\u259e": ((_UR, _LL), 0xFF),
    "\u259f": ((_UR, _LL, _LR), 0xFF),
}

ELEMENTS = {glyph: BlockElement(*entry) for glyph, entry in _TABLE.items()}
