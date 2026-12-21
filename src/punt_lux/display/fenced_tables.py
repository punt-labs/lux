"""Fenced ``csv`` and ``tsv`` blocks drawn as tables inside markdown."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, final

from imgui_bundle import imgui

from punt_lux.display.fenced_rows import FencedRows

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractContextManager

    from punt_lux.wire.model.elements.markdown_features import FencedKind

__all__ = ["FencedTable"]


@final
class FencedTable:
    """Draws fenced blocks as tables, parsing each distinct source once."""

    KEPT: ClassVar[int] = 32
    FLAGS: ClassVar[int] = (
        imgui.TableFlags_.borders
        | imgui.TableFlags_.row_bg
        | imgui.TableFlags_.resizable
        | imgui.TableFlags_.sizing_stretch_prop
    )

    @classmethod
    def drawing(
        cls,
        kind: FencedKind,
        on_broken: Callable[[FencedKind, str], None],
        guard: Callable[[], AbstractContextManager[None]],
    ) -> Callable[[str], None]:
        """Return the function rich_md calls with the source of each ``kind`` block.

        The last few distinct sources stay parsed; ``on_broken`` is told when a
        source does not parse and every draw runs inside ``guard``.
        """
        parsed: dict[str, FencedRows] = {}

        def draw_block(source: str) -> None:
            if source not in parsed:
                parsed[source] = FencedRows(source, kind)
                if parsed[source].is_broken:
                    on_broken(kind, parsed[source].block_id)
                if len(parsed) > cls.KEPT:
                    del parsed[next(iter(parsed))]
            with guard():
                cls._draw(parsed[source])

        return draw_block

    @classmethod
    def _draw(cls, rows: FencedRows) -> None:
        if rows.is_broken:
            imgui.text_disabled("table could not be parsed")
        elif rows.columns and imgui.begin_table(
            f"##fenced_{rows.block_id}", rows.columns, cls.FLAGS
        ):
            try:
                cls._fill(rows)
            finally:
                imgui.end_table()

    @staticmethod
    def _fill(rows: FencedRows) -> None:
        for name in rows.header:
            imgui.table_setup_column(name)
        imgui.table_headers_row()
        for row in rows.body():
            imgui.table_next_row()
            for column, cell in enumerate(row):
                imgui.table_set_column_index(column)
                imgui.text_unformatted(cell)
