"""Fenced ``csv`` and ``tsv`` blocks drawn as tables inside markdown."""

from __future__ import annotations

import csv
import io
import itertools
from collections.abc import Callable
from typing import ClassVar, Self, final

from imgui_bundle import imgui

from punt_lux.wire.model.elements.markdown_features import FencedKind

__all__ = ["FencedTable"]


@final
class FencedTable:
    """The rows of one ``csv`` or ``tsv`` block, and how they are drawn.

    The first row is the header. A block of a thousand rows or more shows its
    first thousand; a row shorter than the header is padded.
    """

    _rows: list[list[str]]
    __slots__ = ("_rows",)

    DELIMITERS: ClassVar[dict[FencedKind, str]] = {"csv": ",", "tsv": "\t"}
    MAX_ROWS: ClassVar[int] = 1000

    def __new__(cls, source: str, kind: FencedKind) -> Self:
        self = super().__new__(cls)
        reader = csv.reader(io.StringIO(source), delimiter=cls.DELIMITERS[kind])
        rows = itertools.islice(reader, cls.MAX_ROWS + 1)
        self._rows = [row for row in rows if row]
        return self

    @property
    def columns(self) -> int:
        """Return the number of columns: the header's."""
        return len(self._rows[0]) if self._rows else 0

    @classmethod
    def drawing(cls, kind: FencedKind) -> Callable[[str], None]:
        """Return the function rich_md calls with the source of each ``kind`` block."""

        def draw_block(source: str) -> None:
            cls(source, kind).draw(f"{hash(source) & 0xFFFFFFFF:x}")

        return draw_block

    def draw(self, block_id: str) -> None:
        """Draw the table where the markdown block stands."""
        if not self.columns:
            return
        flags = (
            imgui.TableFlags_.borders
            | imgui.TableFlags_.row_bg
            | imgui.TableFlags_.resizable
            | imgui.TableFlags_.sizing_stretch_prop
        )
        if not imgui.begin_table(f"##fenced_{block_id}", self.columns, flags):
            return
        try:
            for name in self._rows[0]:
                imgui.table_setup_column(name)
            imgui.table_headers_row()
            for row in self._rows[1:]:
                imgui.table_next_row()
                for column in range(self.columns):
                    imgui.table_set_column_index(column)
                    imgui.text_unformatted(row[column] if column < len(row) else "")
        finally:
            imgui.end_table()
