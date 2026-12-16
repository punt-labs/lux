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

from punt_lux.display.renderers.imgui.table_cell_colors import CellColors

if TYPE_CHECKING:
    from collections.abc import Generator

    from punt_lux.wire.model.elements.table_style import Align, TableStyle

__all__ = ["CellPainter"]

# How far along the free space the text starts: 0 = left edge, 1 = right edge.
_ALIGN_FRACTION: dict[Align, float] = {"left": 0.0, "center": 0.5, "right": 1.0}


@final
class CellPainter:
    """Apply a table's per-column and per-cell style around each cell's paint."""

    _style: TableStyle
    _colors: CellColors
    __slots__ = ("_colors", "_style")

    def __new__(cls, style: TableStyle) -> Self:
        self = super().__new__(cls)
        self._style = style
        self._colors = CellColors.of_style(style)
        return self

    @contextmanager
    def styled(
        self, row_id: str, column: int, text: str, *, shift_cursor: bool = True
    ) -> Generator[None]:
        """Style the cell at (``row_id``, ``column``) for the paint in the block.

        Sets the cell's background and text colour. A plain text cell is aligned
        by moving the cursor before the block runs; a selectable first column
        passes ``shift_cursor=False`` and aligns by ``label_offset`` and
        ``label_at`` instead.
        """
        look = self._colors.of(row_id, column)
        shift = self._room(self._style.align_of(column), text) if shift_cursor else 0.0
        if look.is_plain and shift == 0.0:
            yield
            return
        look.fill.apply()
        if shift:
            imgui.set_cursor_pos_x(imgui.get_cursor_pos_x() + shift)
        look.text.push()
        try:
            yield
        finally:
            look.text.pop()

    def label_offset(self, column: int, text: str) -> float:
        """Return how far a selectable's label sits right of the cell start.

        ``0.0`` for a left-aligned column, and when the text fills the column. A
        span-all selectable aligns its own label against the whole row, so an
        aligned first column draws the selectable empty and places the label
        itself.
        """
        return self._room(self._style.align_of(column), text)

    @staticmethod
    def selectable_size(offset: float, text: str) -> imgui.ImVec2:
        """Return the selectable's size: as tall as ``text`` when its label is hidden.

        A selectable drawn empty has no height of its own, so its hitbox would end
        at the first line of the label placed beside it. Width ``0`` keeps the
        span-all-columns width.
        """
        height = imgui.calc_text_size(text).y if offset else 0.0
        return imgui.ImVec2(0.0, height)

    @staticmethod
    def label_at(origin: imgui.ImVec2, offset: float, text: str) -> None:
        """Draw ``text`` on the cell that starts at ``origin``, ``offset`` along it."""
        imgui.set_cursor_screen_pos(imgui.ImVec2(origin.x + offset, origin.y))
        imgui.text(text)

    @staticmethod
    def _room(align: Align, text: str) -> float:
        """Return the cursor shift that aligns ``text`` in the cell, never negative."""
        if align == "left":
            return 0.0
        room = imgui.get_content_region_avail().x - imgui.calc_text_size(text).x
        return max(room, 0.0) * _ALIGN_FRACTION[align]
