"""CellPainter — a cell's alignment and colour, applied around its paint.

Split from ``TableRowPainter``, which owns the row loops: this owns what makes
one cell look different from the default. ImGui has no alignment flag, so a
right- or centre-aligned cell moves the cursor by the room left in the column
after the text; a selectable first column uses ImGui's selectable text
alignment instead. Text colour is a pushed style colour; a cell background is
the table's per-cell background. A cell with no styling touches no ImGui state.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING, Self, final

from imgui_bundle import imgui

from punt_lux.display.renderers._color import parse_hex_color

if TYPE_CHECKING:
    from collections.abc import Generator

    from punt_lux.wire.model.elements.table_style import Align, CellStyle, TableStyle

__all__ = ["CellPainter"]

# How far along the free space the text starts: 0 = left edge, 1 = right edge.
_ALIGN_FRACTION: dict[Align, float] = {"left": 0.0, "center": 0.5, "right": 1.0}


@final
class CellPainter:
    """Apply a table's per-column and per-cell style around each cell's paint."""

    _style: TableStyle
    _cells: dict[tuple[str, int], CellStyle]
    __slots__ = ("_cells", "_style")

    def __new__(cls, style: TableStyle) -> Self:
        self = super().__new__(cls)
        self._style = style
        self._cells = style.cell_lookup()
        return self

    @contextmanager
    def styled(
        self, row_id: str, column: int, text: str, *, selectable: bool = False
    ) -> Generator[None]:
        """Style the cell at (``row_id``, ``column``) for the paint in the block.

        ``text`` is measured for alignment. ``selectable`` marks a span-all
        selectable cell, which aligns its label through the selectable's own
        text alignment, not a cursor move.
        """
        cell = self._cells.get((row_id, column))
        color = parse_hex_color(self._text_color(cell, column))
        bg = parse_hex_color(cell.bg) if cell is not None and cell.bg else None
        align = self._style.align_of(column)
        if color is None and bg is None and align == "left":
            yield
            return
        if bg is not None:
            imgui.table_set_bg_color(
                imgui.TableBgTarget_.cell_bg, imgui.get_color_u32(imgui.ImVec4(*bg))
            )
        pushed_vars = self._align(align, text, selectable=selectable)
        if color is not None:
            imgui.push_style_color(imgui.Col_.text, imgui.ImVec4(*color))
        try:
            yield
        finally:
            if color is not None:
                imgui.pop_style_color()
            if pushed_vars:
                imgui.pop_style_var(pushed_vars)

    def _text_color(self, cell: CellStyle | None, column: int) -> str:
        """Return the cell's text colour: its own, else its column's, else ``""``."""
        if cell is not None and cell.color:
            return cell.color
        return self._style.color_of(column)

    @staticmethod
    def _align(align: Align, text: str, *, selectable: bool) -> int:
        """Align the next item; return how many style vars were pushed."""
        if align == "left":
            return 0
        if selectable:
            imgui.push_style_var(
                imgui.StyleVar_.selectable_text_align,
                imgui.ImVec2(_ALIGN_FRACTION[align], 0.0),
            )
            return 1
        room = imgui.get_content_region_avail().x - imgui.calc_text_size(text).x
        if room > 0.0:
            imgui.set_cursor_pos_x(
                imgui.get_cursor_pos_x() + room * _ALIGN_FRACTION[align]
            )
        return 0
