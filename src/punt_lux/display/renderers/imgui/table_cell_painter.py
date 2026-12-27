"""CellPainter — a cell's alignment and colour, applied around its paint.

Split from ``TableRowPainter``, which owns the row loops: this owns what makes
one cell look different from the default. ImGui has no alignment flag, so a
right- or centre-aligned cell moves the cursor by the room left in the column
after the text; a selectable first column uses ImGui's selectable text
alignment instead. Text colour is a pushed style colour; a cell background is
the table's per-cell background. A cell with no styling touches no ImGui state.

A sortable table draws its sort arrow at a heading's right edge, so its right-
and centre-aligned columns keep that much room there, in every cell as in the
heading, whether or not the column is the sorted one.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING, Self, final

from imgui_bundle import imgui

from punt_lux.display.renderers.imgui.table_cell_colors import CellColors

if TYPE_CHECKING:
    from collections.abc import Generator, Iterable

    from punt_lux.wire.model.elements.table_style import Align, TableStyle

__all__ = ["CellPainter"]

# How far along the free space the text starts: 0 = left edge, 1 = right edge.
_ALIGN_FRACTION: dict[Align, float] = {"left": 0.0, "center": 0.5, "right": 1.0}
# ImGui's sort arrow is this much of the font size wide, plus the frame padding.
_ARROW_SCALE = 0.65


@final
class CellPainter:
    """Apply a table's per-column and per-cell style around each cell's paint."""

    _style: TableStyle
    _colors: CellColors
    _sortable: bool
    __slots__ = ("_colors", "_sortable", "_style")

    def __new__(cls, style: TableStyle, *, sortable: bool = False) -> Self:
        self = super().__new__(cls)
        self._style = style
        self._sortable = sortable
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
        shift = self.label_offset(column, text) if shift_cursor else 0.0
        if not look.is_plain:
            look.fill.apply()
        if shift:
            imgui.set_cursor_pos_x(imgui.get_cursor_pos_x() + shift)
        if not look.is_plain:
            look.text.push()
        try:
            yield
        finally:
            if not look.is_plain:
                look.text.pop()
        if shift_cursor:
            self.keep_arrow_room(column)

    def label_offset(self, column: int, text: str) -> float:
        """Return how far ``text`` starts right of the cell start to be aligned.

        ``0.0`` for a left-aligned column, and when the text fills the column. A
        span-all selectable aligns its own label against the whole row, so an
        aligned first column draws the selectable empty and places the label
        itself.
        """
        align = self._style.align_of(column)
        if align == "left":
            return 0.0
        room = imgui.get_content_region_avail().x - self._arrow_room(column)
        return max(room - imgui.calc_text_size(text).x, 0.0) * _ALIGN_FRACTION[align]

    def is_aligned(self, column: int) -> bool:
        """Report whether ``column`` places its text away from the left edge."""
        return self._style.align_of(column) != "left"

    def keep_arrow_room(self, column: int) -> None:
        """Count the arrow's room into the width of the text just drawn.

        A column that fits its content is then wide enough for the text and the
        arrow beside it.
        """
        if room := self._arrow_room(column):
            imgui.same_line(0.0, 0.0)
            imgui.dummy(imgui.ImVec2(room, 0.0))

    @staticmethod
    def selectable_size(row_texts: Iterable[str]) -> imgui.ImVec2:
        """Return a row selectable's size: as tall as the row's tallest cell.

        A selectable's own height is its label's, and nothing at all when the
        label is drawn beside it, so its hitbox would end above the lower lines
        of a taller cell. Width ``0`` keeps the span-all-columns width.
        """
        return imgui.ImVec2(0.0, max(imgui.calc_text_size(t).y for t in row_texts))

    @staticmethod
    def label_at(origin: imgui.ImVec2, offset: float, text: str) -> None:
        """Draw ``text`` on the cell that starts at ``origin``, ``offset`` along it."""
        imgui.set_cursor_screen_pos(imgui.ImVec2(origin.x + offset, origin.y))
        imgui.text(text)

    def _arrow_room(self, column: int) -> float:
        """Return the width ``column`` leaves free on its right for the sort arrow.

        This is the whole width ImGui adds to a heading when it works out how
        wide a column must be. Keeping any less, an aligned heading asks for
        more than the column has, and a column that fits its content grows on
        every frame.
        """
        if not (self._sortable and self.is_aligned(column)):
            return 0.0
        style = imgui.get_style()
        return int(imgui.get_font_size() * _ARROW_SCALE + style.frame_padding.x)
