"""TableColumnSync — apply changed column widths and labels to a live table, once.

ImGui keeps each column's width and sort with the table, by column index, and
ignores a new initial weight once the table has been drawn. This tracks the
widths and labels last declared per ImGui table id in the shared ``TableStates``
and, on the frame either changes, asks ImGui to re-initialise the table's
columns from the weights the renderer then declares.

A change of column labels is such a change: ImGui keeps widths and sort by column
index, and the widths cannot be read back per column, so dragged widths do not
follow their label and are reset with the declared ones.

That reset also drops the table's sort order, so the sort is saved every frame,
by column label, and put back on the frame the reset takes effect. The table
keeps one id, so its scroll position and any later drag-resize are untouched.

Removing ``column_widths`` is a change like any other: the columns re-initialise
from the content-fit weights once, then stay where the user leaves them.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, cast, final

from imgui_bundle import imgui

from punt_lux.display.fonts import FontLoader
from punt_lux.display.renderers.imgui.table_sort_carry import TableSortCarry
from punt_lux.display.replica.table_state import TableState
from punt_lux.display.replica.table_states import TableStates

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.display.renderers.imgui.table_heading import TableHeading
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
        self._table = states.state_for(imgui.get_id(table_id), imgui.get_frame_count())
        for key in states.take_evicted():
            self._forget_imgui_table(key)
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

    def begin(
        self,
        widths: tuple[float, ...],
        columns: Sequence[str],
        *,
        is_new_table: bool,
    ) -> None:
        """Call right after ``begin_table``, before the columns are declared.

        A table ImGui has just created starts from a clean record. One with no
        record of applied widths adopts them without a reset. Otherwise, widths
        or column labels that differ from the last declared ones arm a reset that
        ImGui applies at the start of its next frame.
        """
        self._ask_no_room_for_scrollbar()
        if is_new_table:
            self._table.forget()
        if self._table.note_declared(widths, columns):
            imgui.internal.get_current_table().is_reset_all_request = True
            self._table.arm_reset()

    @staticmethod
    def _ask_no_room_for_scrollbar() -> None:
        """Let a window being fitted across count this table's columns alone.

        ImGui gives such a window room for a scrollbar when its content is too
        tall. A table that already has one would ask for that room a second time.
        """
        table = imgui.internal.get_current_table()
        if table.outer_window.root_window.auto_fit_frames_x > 0:
            inner = table.inner_window
            inner.scrollbar_sizes = imgui.ImVec2(0.0, inner.scrollbar_sizes.y)

    @property
    def fit_width(self) -> float:
        """Return the width ImGui last measured the columns to need, ``0`` if none."""
        return self._table.fit.pixels

    def measure_fit(self) -> None:
        """Record the width ImGui says the current table's columns need."""
        self._table.fit.record(
            imgui.internal.get_current_table().columns_auto_fit_width
        )

    def header_row(self, heading: TableHeading) -> None:
        """Draw the header row, carrying the sort across a reset that has run.

        A table that is not sortable takes no sort, so its reset stays pending and
        the sort comes back once it is sortable again.
        """
        reset_has_run = (
            self._table.is_reset_pending
            and not self._reset_is_armed_this_frame()
            and self._sort.is_accepted()
        )
        with FontLoader.header_face():
            self._sort.header_row(heading, reset_has_run=reset_has_run)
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
    def _forget_imgui_table(table_key: int) -> None:
        """Have ImGui drop a table whose record was evicted, so it starts fresh."""
        # The binding returns None for an unknown id (the stub omits the Optional).
        table = cast(
            "imgui.internal.Table | None", imgui.internal.table_find_by_id(table_key)
        )
        if table is not None:
            imgui.internal.table_remove(table)

    @staticmethod
    def _reset_is_armed_this_frame() -> bool:
        """Report whether ImGui has yet to process the reset armed this frame."""
        return imgui.internal.get_current_table().is_reset_all_request
