"""Fenced ``csv`` and ``tsv`` blocks drawn as tables inside markdown."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, final

from imgui_bundle import imgui

from punt_lux.display.fenced_rows import FencedRows

if TYPE_CHECKING:
    from collections.abc import Callable

    from imgui_bundle import rich_md

    from punt_lux.display.fenced_support import TableSupport
    from punt_lux.wire.model.elements.markdown_features import FencedKind

__all__ = ["FencedTable"]


@final
class FencedTable:
    """Draws fenced blocks as tables, parsing each distinct source once."""

    KEPT: ClassVar[int] = 32
    # The borders and proportional columns of rich_md's own tables, so a csv block
    # and a pipe table in one document look alike.
    FLAGS: ClassVar[int] = (
        imgui.TableFlags_.borders | imgui.TableFlags_.sizing_stretch_prop
    )

    @classmethod
    def drawing(cls, kind: FencedKind, support: TableSupport) -> Callable[[str], None]:
        """Return the function rich_md calls with the source of each ``kind`` block.

        The last few distinct sources stay parsed; ``support`` is told when a
        source does not parse and guards every draw.
        """
        parsed: dict[str, FencedRows] = {}

        def draw_block(source: str) -> None:
            if source not in parsed:
                parsed[source] = FencedRows(source, kind)
                if parsed[source].is_broken:
                    support.broken(kind, parsed[source].block_id)
                if len(parsed) > cls.KEPT:
                    del parsed[next(iter(parsed))]
            with support.guarding():
                cls._draw(parsed[source], support)

        return draw_block

    @classmethod
    def _draw(cls, rows: FencedRows, support: TableSupport) -> None:
        if rows.is_broken:
            imgui.text_disabled("table could not be parsed")
        elif rows.columns:
            cls._table(rows, support)

    @classmethod
    def _table(cls, rows: FencedRows, support: TableSupport) -> None:
        # A table takes the width its columns need, left at the text margin, and
        # no more than the frame offers.
        wanted = imgui.get_font_size() * rows.width_ems()
        width = min(wanted, imgui.get_content_region_avail().x)
        if imgui.begin_table(
            f"##fenced_{rows.block_id}",
            rows.columns,
            cls.FLAGS,
            imgui.ImVec2(width, 0.0),
        ):
            try:
                cls._fill(rows, support.bold_face())
            finally:
                imgui.end_table()

    @classmethod
    def _fill(cls, rows: FencedRows, bold: rich_md.SizedFont) -> None:
        numeric = [rows.is_numeric(c) for c in range(rows.columns)]
        for column, name in enumerate(rows.header):
            # Columns share the width in proportion to their widest cell, as
            # rich_md's own tables do.
            imgui.table_setup_column(
                name, imgui.TableColumnFlags_.none, rows.weight(column) + 2.0
            )
        imgui.table_next_row()
        imgui.push_font(bold.font, bold.size)
        try:
            cls._cells(rows.header, numeric)
        finally:
            imgui.pop_font()
        for row in rows.body():
            imgui.table_next_row()
            cls._cells(row, numeric)

    @staticmethod
    def _cells(cells: list[str], numeric: list[bool]) -> None:
        """Draw one row; a numeric column's cells end at the cell's right edge."""
        for column, cell in enumerate(cells):
            imgui.table_set_column_index(column)
            if numeric[column]:
                room = imgui.get_content_region_avail().x
                shift = max(room - imgui.calc_text_size(cell).x, 0.0)
                imgui.set_cursor_pos_x(imgui.get_cursor_pos_x() + shift)
            imgui.text_unformatted(cell)
