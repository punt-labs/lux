"""The dots of each braille pattern, painted from the cell.

The terminal's fonts have no braille on macOS, and programs draw graphs and
spinners with it, so the dots must land on an even grid across cells and rows.
"""

from __future__ import annotations

from punt_lux.display.terminal.block_element import BlockElement, Eighths

__all__ = ["BRAILLE"]

# Dot n of U+2800+mask is bit n-1: (column, row) in the two-by-four cell.
_PLACES = ((0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2), (0, 3), (1, 3))


def _dot(column: int, row: int) -> Eighths:
    """Return one dot, a quarter of the cell wide, centred in its eighth."""
    left, top = 4 * column + 1, 2 * row + 0.5
    return (left, top, left + 2, top + 1)


# U+2800 is the blank pattern: it has no dot and is left as a space.
BRAILLE = {
    chr(0x2800 + mask): BlockElement(
        tuple(_dot(*place) for bit, place in enumerate(_PLACES) if mask >> bit & 1)
    )
    for mask in range(1, 256)
}
