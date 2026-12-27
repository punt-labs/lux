"""TableHeading — a table's header row, each label placed as its cells are."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from imgui_bundle import imgui

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.display.renderers.imgui.table_cell_painter import CellPainter

__all__ = ["TableHeading"]


@final
class TableHeading:
    """Draw the header row so a heading sits over what its column holds.

    ImGui's own header row starts every label at the left edge. This submits the
    same header cells, moving only the label: ImGui's header hit box spans the
    whole cell wherever the label starts, so sorting, resizing, reordering and
    the column menu are ImGui's, unchanged.
    """

    _columns: Sequence[str]
    _cells: CellPainter
    __slots__ = ("_cells", "_columns")

    def __new__(cls, columns: Sequence[str], cells: CellPainter) -> Self:
        self = super().__new__(cls)
        self._columns = columns
        self._cells = cells
        return self

    @property
    def columns(self) -> Sequence[str]:
        """Return the column labels, in declared order."""
        return self._columns

    def draw(self) -> None:
        """Draw the header row of the current table."""
        height = imgui.internal.table_get_header_row_height()
        imgui.table_next_row(int(imgui.TableRowFlags_.headers.value), height)
        top = imgui.get_cursor_screen_pos().y
        for column, name in enumerate(self._columns):
            if not imgui.table_set_column_index(column):
                continue
            imgui.push_id(column)
            shift = self._cells.label_offset(column, name.partition("##")[0])
            if shift:
                imgui.set_cursor_pos_x(imgui.get_cursor_pos_x() + shift)
            imgui.table_header(name)
            imgui.pop_id()
        self._open_table_menu(top, height)

    def _open_table_menu(self, top: float, height: float) -> None:
        """Open the table's menu on a right-click past the last column.

        Only inside the header row, as ImGui's own header row does. The column
        count names the whole table; ``-1`` would name the column drawn last.
        """
        if (
            imgui.is_mouse_released(imgui.MouseButton_.right)
            and imgui.table_get_hovered_column() == len(self._columns)
            and top <= imgui.get_mouse_pos().y < top + height
        ):
            imgui.internal.table_open_context_menu(len(self._columns))
