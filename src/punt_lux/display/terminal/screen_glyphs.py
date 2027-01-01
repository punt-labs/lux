"""The characters of one terminal's screen, walked across soft-wrapped rows."""

from __future__ import annotations

import itertools
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from operator import attrgetter
from typing import Final, Self, final

from punt_lux.terminal.ffi import Terminal
from punt_lux.terminal.ffi_screen_cells import ScreenCells

__all__ = [
    "BREAK",
    "REACH",
    "CellSpan",
    "ScreenGlyph",
    "ScreenGlyphs",
    "UnbrokenText",
]

# A row counted from the top of scrollback, then its first and last column.
type CellSpan = tuple[int, int, int]

# White space and controls end a link, and so do the quotes and angle brackets
# written around one and the bars and box lines drawn beside one.
BREAK: Final = re.compile(
    r'[\s\x00-\x1f<>"`|\u00ab\u00bb\u2018\u201c\u201d\u2500-\u259f]'
)
REACH: Final = 2049  # cells read each way: one more than a browser URL may hold


@dataclass(frozen=True, slots=True)
class ScreenGlyph:
    """One character on the screen: a wide one covers two cells."""

    col: int
    row: int
    width: int  # zero for the cell left blank before a wrapped wide character
    text: str
    target: str  # the OSC 8 link it carries, or empty

    @property
    def is_address_text(self) -> bool:
        """Return whether the character may be part of a link written as text."""
        return not self.target and not BREAK.search(self.text)

    @staticmethod
    def spans(run: list[ScreenGlyph]) -> tuple[CellSpan, ...]:
        """Return the cells ``run`` covers, one span to a row."""
        return tuple(
            (row, line[0].col, line[-1].col + line[-1].width - 1)
            for row, line in (
                (row, list(group))
                for row, group in itertools.groupby(run, attrgetter("row"))
            )
        )


@dataclass(frozen=True, slots=True)
class UnbrokenText:
    """The text around a character, up to what breaks it off on each side."""

    text: str
    pointed: int  # where the character's own text starts in it
    before: str  # what broke it off, empty where nothing was read
    after: str


@final
class ScreenGlyphs:
    """The characters of one screen, read across soft-wrapped rows."""

    _cells: ScreenCells
    _cols: int
    _rows: int
    __slots__ = ("_cells", "_cols", "_rows")

    def __new__(cls, term: Terminal) -> Self:
        self = super().__new__(cls)
        self._cells = ScreenCells(term)
        self._cols = self._cells.cols
        self._rows = self._cells.rows
        return self

    def at(self, col: int, row: int) -> ScreenGlyph:
        """Return the character covering a cell."""
        cell = self._cells.read(col, row)
        if cell.width == "tail":
            return self.at(col - 1, row)
        if cell.width == "head":
            return ScreenGlyph(col, row, 0, "", "")
        width = 2 if cell.width == "wide" else 1
        return ScreenGlyph(col, row, width, cell.text, cell.target)

    def text_to(self, glyph: ScreenGlyph, reach: int) -> str:
        """Return the text of up to ``reach`` cells ending at ``glyph``, in one read."""
        first = max(0, glyph.row * self._cols + glyph.col - reach)
        row, col = divmod(first, self._cols)
        return self._cells.text((col, row), (glyph.col, glyph.row))

    def text_from(self, glyph: ScreenGlyph, reach: int) -> str:
        """Return the text of up to ``reach`` cells from ``glyph``, in one read."""
        last = min(
            glyph.row * self._cols + glyph.col + reach, self._rows * self._cols - 1
        )
        row, col = divmod(last, self._cols)
        return self._cells.text((glyph.col, glyph.row), (col, row))

    def unbroken(
        self, glyph: ScreenGlyph, reach: int
    ) -> UnbrokenText | None:  # None: it starts ``reach`` or more back
        """Return the text around ``glyph`` that nothing breaks, in two reads."""
        read = self.text_to(glyph, reach)
        start = max((found.end() for found in BREAK.finditer(read)), default=0)
        head = read[start:]
        if len(head) >= reach:
            return None
        rest = self.text_from(glyph, reach)
        broke = BREAK.search(rest)
        ahead = rest[: broke.start()] if broke else rest
        return UnbrokenText(
            head + ahead[len(glyph.text) :],
            len(head) - len(glyph.text),
            read[start - 1 : start],
            broke[0] if broke else "",
        )

    def plain_spans(
        self, glyph: ScreenGlyph, back: int, length: int
    ) -> tuple[CellSpan, ...] | None:  # None: a row holds a link, so walk it
        """Return the spans of ``length`` one-cell characters, without reading them.

        They start ``back`` cells before ``glyph``, across soft-wrapped rows.
        """
        first = glyph.row * self._cols + glyph.col - back
        last = first + length - 1
        rows = range(first // self._cols, last // self._cols + 1)
        if any(self._cells.has_links(row) for row in rows):
            return None
        return tuple(
            (
                row,
                max(first - row * self._cols, 0),
                min(last - row * self._cols, self._cols - 1),
            )
            for row in rows
        )

    def run(
        self,
        glyph: ScreenGlyph,
        belongs: Callable[[ScreenGlyph], bool],
        reach: int = REACH,
    ) -> list[ScreenGlyph]:
        """Return the unbroken run around ``glyph`` of characters that belong."""
        before = list(self._walk(glyph, self._before, belongs, reach))
        after = self._walk(glyph, self._after, belongs, reach)
        return [*reversed(before), glyph, *after]

    def following(
        self, glyph: ScreenGlyph, belongs: Callable[[ScreenGlyph], bool]
    ) -> Iterator[ScreenGlyph]:
        """Yield the characters after ``glyph`` for as long as they belong."""
        return self._walk(glyph, self._after, belongs, REACH)

    def beside(self, run: list[ScreenGlyph]) -> tuple[str, str]:
        """Return the characters on either side of ``run``, empty at a line's end."""
        before, after = self._before(run[0]), self._after(run[-1])
        return (
            before.text if before else "",
            after.text if after else "",
        )

    @staticmethod
    def _walk(
        glyph: ScreenGlyph,
        step: Callable[[ScreenGlyph], ScreenGlyph | None],  # None: the line ends
        belongs: Callable[[ScreenGlyph], bool],
        reach: int,
    ) -> Iterator[ScreenGlyph]:
        here, found = step(glyph), 0
        while here is not None and found < reach:
            if here.width:
                if not belongs(here):
                    return
                yield here
                found += 1
            here = step(here)

    def _before(
        self, glyph: ScreenGlyph
    ) -> ScreenGlyph | None:  # None: the line starts here
        if glyph.col:
            return self.at(glyph.col - 1, glyph.row)
        if glyph.row and self._cells.continues(glyph.row):
            return self.at(self._cols - 1, glyph.row - 1)
        return None

    def _after(
        self, glyph: ScreenGlyph
    ) -> ScreenGlyph | None:  # None: the line ends here
        col = glyph.col + max(glyph.width, 1)
        if col < self._cols:
            return self.at(col, glyph.row)
        # A scroll region can leave the last row flagged as wrapping.
        if glyph.row + 1 < self._rows and self._cells.wraps(glyph.row):
            return self.at(0, glyph.row + 1)
        return None
