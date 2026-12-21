"""The parsed rows of one fenced ``csv`` or ``tsv`` block."""

from __future__ import annotations

import csv
import io
import itertools
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.markdown_extent import MarkdownExtent

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.markdown_features import FencedKind

__all__ = ["FencedRows"]


@final
class FencedRows:
    """The rows of one block; the first is the header.

    A block of a thousand rows or more keeps its first thousand. A source that
    does not parse has no rows and says so.
    """

    _rows: list[list[str]]
    _is_broken: bool
    _id: str
    __slots__ = ("_id", "_is_broken", "_rows")

    DELIMITERS: ClassVar[dict[FencedKind, str]] = {"csv": ",", "tsv": "\t"}
    MAX_ROWS: ClassVar[int] = 1000

    def __new__(cls, source: str, kind: FencedKind) -> Self:
        self = super().__new__(cls)
        self._id = f"{hash(source) & 0xFFFFFFFF:x}"
        reader = csv.reader(io.StringIO(source), delimiter=cls.DELIMITERS[kind])
        try:
            rows = list(itertools.islice(reader, cls.MAX_ROWS + 1))
        except csv.Error:
            self._rows, self._is_broken = [], True
        else:
            self._rows = cls._trimmed(rows)
            self._is_broken = False
        return self

    @staticmethod
    def _trimmed(rows: list[list[str]]) -> list[list[str]]:
        """Return the non-empty rows with surrounding whitespace cut from each cell."""
        return [[cell.strip() for cell in row] for row in filter(None, rows)]

    @property
    def block_id(self) -> str:
        """Return the short id of the source, stable for equal sources."""
        return self._id

    @property
    def is_broken(self) -> bool:
        """Return whether the source failed to parse."""
        return self._is_broken

    @property
    def columns(self) -> int:
        """Return the number of columns: the header's."""
        return len(self._rows[0]) if self._rows else 0

    @property
    def header(self) -> list[str]:
        """Return the first row."""
        return self._rows[0]

    def weight(self, column: int) -> int:
        """Return the width of ``column``'s widest cell, in characters."""
        cells = [self._cell(row, column) for row in self._rows]
        return max(map(len, cells))

    def width_ems(self) -> float:
        """Return the width, in ems, the columns need."""
        return MarkdownExtent.columns_ems(map(self.weight, range(len(self._rows[0]))))

    def is_numeric(self, column: int) -> bool:
        """Return whether every body cell of ``column`` parses as a number."""
        cells = [self._cell(row, column) for row in self._rows[1:]]
        return bool(cells) and all(self._is_number(cell) for cell in cells)

    @staticmethod
    def _cell(row: list[str], column: int) -> str:
        return row[column] if column < len(row) else ""

    @staticmethod
    def _is_number(cell: str) -> bool:
        try:
            float(cell)
        except ValueError:
            return False
        return True

    def body(self) -> list[list[str]]:
        """Return the rows after the header, each cut or padded to its width."""
        width = self.columns
        return [row[:width] + [""] * (width - len(row)) for row in self._rows[1:]]
