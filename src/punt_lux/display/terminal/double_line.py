"""DoubleLine -- a box character with a double line, painted from its cell.

A double line is two light strokes with a gap one stroke wide between them.
Where it meets another line, each of its strokes stops at the first stroke it
reaches or runs around the outside of the corner, so the gap stays open.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Self

from punt_lux.display.terminal.line_element import LineElement

if TYPE_CHECKING:
    from punt_lux.display.terminal.block_element import Fill

__all__ = ["DoubleLine"]

_SINGLE, _DOUBLE = 1, 2  # strokes in an arm; 0 is no arm


@dataclass(frozen=True, slots=True)
class _Arm:
    """An arm that enters its cell from the left or the top, and what it meets.

    ``before`` and ``after`` are the arms to either side of it: up and down for
    one from the left, left and right for one from the top. The other two ways
    in are these, mirrored.
    """

    strokes: int
    opposite: int
    before: int
    after: int

    def reaches(self) -> list[tuple[float, float]]:
        """Return each stroke: how far off the centre line it is, and its end.

        Both are in strokes from the cell's centre; an end is positive when it
        is past the centre.
        """
        match self.strokes:
            case 0:
                return []
            case 1:
                return [(0, self._single_end())]
            case _:
                return [
                    (-1, self._double_end(self.before, self.after)),
                    (1, self._double_end(self.after, self.before)),
                ]

    def _single_end(self) -> float:
        if self.opposite:
            return 0  # the arm across from it carries the line on
        through = self.before and self.after
        return -0.5 if through else 1.5  # the near stroke, or around both

    def _double_end(self, near: int, far: int) -> float:
        """Return the end of the stroke on the side of the arm ``near``."""
        if near == _DOUBLE:
            return -0.5
        if near == _SINGLE:
            return 0.5
        if self.opposite:
            return 0
        return far - 0.5  # around the outside of the corner


@dataclass(frozen=True, slots=True)
class DoubleLine:
    """One character with a double line: the strokes in each of its arms."""

    _STROKES: ClassVar[dict[str, int]] = {"SINGLE": _SINGLE, "DOUBLE": _DOUBLE}

    left: int = 0
    up: int = 0
    right: int = 0
    down: int = 0

    @classmethod
    def named(cls, glyph: str) -> Self:
        """Read the arms from the character's Unicode name."""
        return cls(**LineElement.arms(glyph, cls._STROKES))

    def fills(self, col: int, count: int) -> list[Fill]:
        """Return the rectangles of ``count`` of this character from ``col``.

        A straight horizontal run is one rectangle a stroke.
        """
        if not (self.up or self.down):
            return [
                (col, 0, 0.5, off - 0.5, col + count, 0, 0.5, off + 0.5, 0xFF)
                for off in (-1, 1)
            ]
        return [fill for x in range(col, col + count) for fill in self._cell(x)]

    def _cell(self, col: int) -> list[Fill]:
        x = col + 0.5
        left = _Arm(self.left, self.right, self.up, self.down).reaches()
        right = _Arm(self.right, self.left, self.up, self.down).reaches()
        up = _Arm(self.up, self.down, self.left, self.right).reaches()
        down = _Arm(self.down, self.up, self.left, self.right).reaches()
        return [
            *((col, 0, 0.5, o - 0.5, x, end, 0.5, o + 0.5, 0xFF) for o, end in left),
            *(
                (x, -end, 0.5, o - 0.5, col + 1, 0, 0.5, o + 0.5, 0xFF)
                for o, end in right
            ),
            *((x, o - 0.5, 0, 0, x, o + 0.5, 0.5, end, 0xFF) for o, end in up),
            *((x, o - 0.5, 0.5, -end, x, o + 0.5, 1, 0, 0xFF) for o, end in down),
        ]
