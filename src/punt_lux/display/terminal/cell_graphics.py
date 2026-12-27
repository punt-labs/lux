"""CellGraphics -- the characters painted from the cell instead of the font.

A font draws box lines and block characters to its own ascent and descent,
which do not match the terminal's cell: the glyphs reach into the cells around
them. These characters are geometry, so they are painted from the cell.
"""

from __future__ import annotations

import itertools
import re
from functools import lru_cache
from typing import TYPE_CHECKING, ClassVar
from unicodedata import name

from punt_lux.display.terminal.block_element import ELEMENTS as BLOCKS
from punt_lux.display.terminal.braille_element import BRAILLE
from punt_lux.display.terminal.double_line import DoubleLine
from punt_lux.display.terminal.line_element import ARCS, LineElement

if TYPE_CHECKING:
    from punt_lux.display.terminal.block_element import BlockElement, Fill
    from punt_lux.display.terminal.line_element import Arc
    from punt_lux.display.terminal.model import Run

__all__ = ["CellGraphics"]

# Light, heavy and double box lines, the rounded corners, the block elements,
# then braille.
_PAINTED = re.compile(
    "([\u2500-\u2503\u250c-\u254b\u2550-\u2570\u2574-\u259f\u2801-\u28ff]+)"
)


class CellGraphics:
    """Cut runs at the painted characters and give each stretch its rectangles."""

    PATTERN: ClassVar[re.Pattern[str]] = _PAINTED
    _ELEMENTS: ClassVar[dict[str, BlockElement | LineElement | DoubleLine]] = {
        **BLOCKS,
        **BRAILLE,
        **{
            glyph: (DoubleLine if "DOUBLE" in name(glyph) else LineElement).named(glyph)
            for glyph in map(chr, range(0x2500, 0x2580))
            if _PAINTED.fullmatch(glyph) and glyph not in ARCS
        },
    }

    @classmethod
    def apart(cls, run: Run) -> list[Run]:
        """Cut ``run`` so each stretch of painted characters is a run of its own.

        A wide glyph or a cluster is one glyph from the font and stays whole.
        """
        run.text = run.text.replace("\u2800", " ")  # blank braille: no glyph
        if run.wide or len(run.text) != run.ncells or not cls.PATTERN.search(run.text):
            return [run]
        if cls.PATTERN.fullmatch(run.text):  # every cell of an image in blocks
            run.fills = cls.fills(run.text, run.x)
            run.arcs = cls.arcs(run.text, run.x)
            return [run]
        pieces: list[Run] = []
        x = run.x
        for index, text in enumerate(cls.PATTERN.split(run.text)):  # odd: painted
            if text:
                pieces.append(cls._piece(run, x, text, painted=index % 2 == 1))
                x += len(text)
        return pieces

    @classmethod
    def _piece(cls, run: Run, x: int, text: str, *, painted: bool) -> Run:
        return type(run)(
            x,
            text,
            len(text),
            run.fg,
            run.bold,
            run.italic,
            run.underline,
            fills=cls.fills(text, x) if painted else (),
            arcs=cls.arcs(text, x) if painted else (),
        )

    @classmethod
    @lru_cache(maxsize=8192)  # rows repeat, and a rebuild asks cell by cell
    def fills(cls, text: str, col: int) -> tuple[Fill, ...]:
        """Return the rectangles of the painted characters ``text`` at ``col``."""
        fills: list[Fill] = []
        for glyph, same in itertools.groupby(text):
            count = sum(1 for _ in same)
            if glyph not in ARCS:
                fills += cls._ELEMENTS[glyph].fills(col, count)
            col += count
        return tuple(fills)

    @staticmethod
    def arcs(text: str, col: int) -> tuple[Arc, ...]:
        """Return the rounded corners among ``text`` at ``col``."""
        return tuple(
            (col + index, *ARCS[glyph])
            for index, glyph in enumerate(text)
            if glyph in ARCS
        )
