"""TableColumnSync — apply changed column widths to a live table, once.

ImGui keeps each column's width with the table and ignores a new initial weight
once the table has been drawn. This tracks the widths last applied per element in
the Display's ``WidgetState`` and, on the frame they change, asks ImGui to
re-initialise the table's columns from the weights the renderer then declares.

That reset also drops the table's sort order, so the sort is saved every frame
and put back on the frame the reset takes effect. The table keeps one id, so its
scroll position and any later drag-resize are untouched.

Removing ``column_widths`` is a change like any other: the columns re-initialise
from the content-fit weights once, then stay where the user leaves them.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, cast, final

from imgui_bundle import imgui

from punt_lux.display.renderers.imgui.table_sort_carry import TableSortCarry
from punt_lux.display.replica.table_state import TableState, TableStates

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.display.replica.saved_sort import SortSpecs

__all__ = ["TableColumnSync"]


@final
class TableColumnSync:
    """Track one table's applied widths and carry its sort across a reset."""

    _table: TableState
    _sort: TableSortCarry
    __slots__ = ("_sort", "_table")

    def __new__(cls, states: TableStates, table_id: str) -> Self:
        self = super().__new__(cls)
        self._table = states.state_for(imgui.get_id(table_id))
        self._sort = TableSortCarry(self._table)
        return self

    @staticmethod
    def is_known(table_id: str) -> bool:
        """Report whether ImGui already holds a table under ``table_id``."""
        # The binding returns None for an unknown id; the stub omits the Optional.
        table = cast(
            "imgui.internal.Table | None",
            imgui.internal.table_find_by_id(imgui.get_id(table_id)),
        )
        return table is not None

    def begin(self, widths: tuple[float, ...], *, is_new_table: bool) -> None:
        """Call right after ``begin_table``, before the columns are declared.

        A table ImGui has just created starts from a clean record. One with no
        record of applied widths adopts them without a reset. Otherwise, widths
        that differ from the last applied ones arm a reset that ImGui applies at
        the start of its next frame.
        """
        if is_new_table:
            self._table.forget()
        if self._table.record_widths(widths):
            imgui.internal.get_current_table().is_reset_all_request = True
            self._table.arm_reset()

    def header_row(self, columns: Sequence[str]) -> None:
        """Draw the header row, carrying the sort across a reset that has run."""
        reset_has_run = (
            self._table.is_reset_pending and not self._reset_is_armed_this_frame()
        )
        self._sort.header_row(columns, reset_has_run=reset_has_run)
        if reset_has_run:
            self._table.reset_ran()

    def record_sort(self, columns: Sequence[str]) -> SortSpecs:
        """Save the live sort so a reset can restore it; return it.

        On the frame that arms a reset the live sort is still indexed by the
        previous columns, so it is not saved: the saved one already names them.
        """
        if self._reset_is_armed_this_frame():
            return self._sort.live()
        return self._sort.record_live(columns)

    @staticmethod
    def _reset_is_armed_this_frame() -> bool:
        """Report whether ImGui has yet to process the reset armed this frame."""
        return imgui.internal.get_current_table().is_reset_all_request
