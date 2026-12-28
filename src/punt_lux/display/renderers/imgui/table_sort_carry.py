"""TableSortCarry — carry a table's sort across a column reset; a click wins."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from imgui_bundle import imgui

from punt_lux.display.replica.saved_sort import SortSpecs
from punt_lux.display.replica.table_state import TableState

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.display.renderers.imgui.table_heading import TableHeading

__all__ = ["TableSortCarry"]


@final
class TableSortCarry:
    """Read, save and restore one table's sort around the header row.

    A column reset drops ImGui's sort order. The sort is saved every frame and put
    back once the reset has run, except that a header click in the same row is
    fresh input and wins.
    """

    _table: TableState
    __slots__ = ("_table",)

    def __new__(cls, table: TableState) -> Self:
        self = super().__new__(cls)
        self._table = table
        return self

    def record_live(self, columns: Sequence[str]) -> SortSpecs:
        """Save the live sort for a later reset and return it.

        The frame that arms a reset still holds the viewer's sort (ImGui applies
        the reset at the start of the next frame), and the frame after it has
        already had the saved sort restored, so every frame's live sort is the
        viewer's.
        """
        live = self.live()
        self._table.save_sort(live, columns)
        return live

    def header_row(self, heading: TableHeading, *, reset_has_run: bool) -> None:
        """Draw the header row; carry a click in it, else restore after a reset."""
        before = self.live()
        heading.draw()
        after = self.live()
        if after != before:
            self._table.save_sort(after, heading.columns)
        elif reset_has_run:
            self._restore(heading.columns)

    @staticmethod
    def is_accepted() -> bool:
        """Report whether the current table can be given a sort.

        ImGui offers no sort direction on any column of a table that is not
        sortable, and asserts when one is set there.
        """
        flags = imgui.internal.get_current_table().flags
        return bool(flags & int(imgui.TableFlags_.sortable.value))

    @staticmethod
    def live() -> SortSpecs:
        """Return ``(column_index, ascending)`` from ImGui's live sort specs."""
        # None when nothing is sorted.
        sort_specs = imgui.table_get_sort_specs()
        if sort_specs is None or sort_specs.specs_count == 0:
            return ()
        ascending = int(imgui.SortDirection.ascending)
        specs = (sort_specs.get_specs(i) for i in range(sort_specs.specs_count))
        return tuple(
            (spec.column_index, int(spec.sort_direction) == ascending) for spec in specs
        )

    def _restore(self, columns: Sequence[str]) -> None:
        """Put the saved sort back onto the columns that still carry its labels."""
        for rank, (column, ascending) in enumerate(self._table.sort_within(columns)):
            direction = (
                imgui.SortDirection.ascending
                if ascending
                else imgui.SortDirection.descending
            )
            # The first replaces the reset's default sort; the rest add to it.
            imgui.internal.table_set_column_sort_direction(
                column, direction, append_to_sort_specs=rank > 0
            )
