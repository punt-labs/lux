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

from typing import Self, cast, final

from imgui_bundle import imgui

from punt_lux.display.replica.table_state import SortSpecs, TableState
from punt_lux.display.replica.widget_state import WidgetState

__all__ = ["TableColumnSync"]


@final
class TableColumnSync:
    """Track one table's applied widths and carry its sort across a reset."""

    _table: TableState
    __slots__ = ("_table",)

    def __new__(cls, state: WidgetState, element_id: str) -> Self:
        self = super().__new__(cls)
        self._table = state.table_state(element_id)
        return self

    def is_known(self, table_id: str) -> bool:
        """Report whether ImGui already holds a table under ``table_id``."""
        # The binding returns None for an unknown id; the stub omits the Optional.
        table = cast(
            "imgui.internal.Table | None",
            imgui.internal.table_find_by_id(imgui.get_id(table_id)),
        )
        return table is not None

    def begin(self, widths: tuple[float, ...], *, is_new_table: bool) -> None:
        """Call right after ``begin_table``, before the columns are declared.

        A table ImGui has just created needs no reset. Otherwise, widths that
        differ from the last applied ones arm a reset that ImGui applies at the
        start of its next frame.
        """
        if self._table.widths is None and not widths:
            # No record and nothing supplied: a record lost, not a change. The
            # native table keeps its columns.
            self._table.widths = ()
            return
        if self._table.widths == widths:
            return
        self._table.widths = widths
        if not is_new_table:
            imgui.internal.get_current_table().is_reset_all_request = True
            self._table.is_reset_pending = True

    def restore_sort(self) -> None:
        """Call after the header row: put the saved sort back once a reset ran."""
        if not self._table.is_reset_pending:
            return
        if self._reset_is_armed_this_frame():
            return
        self._table.is_reset_pending = False
        for rank, (column, ascending) in enumerate(self._saved_sort()):
            direction = (
                imgui.SortDirection.ascending
                if ascending
                else imgui.SortDirection.descending
            )
            # The first replaces the reset's default sort; the rest add to it.
            imgui.internal.table_set_column_sort_direction(
                column, direction, append_to_sort_specs=rank > 0
            )

    def record_sort(self, specs: SortSpecs) -> None:
        """Remember the live sort so a reset can restore it."""
        if not self._table.is_reset_pending:
            self._table.sort = specs

    def _reset_is_armed_this_frame(self) -> bool:
        """Report whether ImGui has yet to process the reset armed this frame."""
        return imgui.internal.get_current_table().is_reset_all_request

    def _saved_sort(self) -> SortSpecs:
        """Return the sort saved before the reset, in priority order.

        A column the table no longer has is dropped: it would index past ImGui's
        column array.
        """
        columns = imgui.internal.get_current_table().columns_count
        return tuple(spec for spec in self._table.sort if spec[0] < columns)
