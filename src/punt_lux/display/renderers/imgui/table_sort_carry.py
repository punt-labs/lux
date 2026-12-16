"""TableSortCarry — carry a table's sort across a column reset; a click wins."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, cast, final

from imgui_bundle import imgui

from punt_lux.display.replica.saved_sort import SavedSort, SortSpecs
from punt_lux.display.replica.table_state import TableState

if TYPE_CHECKING:
    from collections.abc import Sequence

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
        self._table.save_sort(SavedSort.from_live(live, columns))
        return live

    def header_row(self, columns: Sequence[str], *, reset_has_run: bool) -> None:
        """Draw the header row; carry a click in it, else restore after a reset."""
        before = self.live()
        imgui.table_headers_row()
        after = self.live()
        if after != before:
            self._table.save_sort(SavedSort.from_live(after, columns))
        elif reset_has_run:
            self._restore(columns)

    @staticmethod
    def live() -> SortSpecs:
        """Return ``(column_index, ascending)`` from ImGui's live sort specs."""
        # The binding returns None when nothing is sorted (the stub omits the
        # Optional), so widen before the guard rather than crash on ``.specs``.
        sort_specs = cast("imgui.TableSortSpecs | None", imgui.table_get_sort_specs())
        if sort_specs is None or sort_specs.specs_count == 0:
            return ()
        ascending = int(imgui.SortDirection.ascending)
        specs = (sort_specs.get_specs(i) for i in range(sort_specs.specs_count))
        return tuple(
            (spec.column_index, int(spec.sort_direction) == ascending) for spec in specs
        )

    def _restore(self, columns: Sequence[str]) -> None:
        """Put the saved sort back onto the columns that still carry its labels."""
        for rank, (column, ascending) in enumerate(
            self._table.saved_sort.within(columns)
        ):
            direction = (
                imgui.SortDirection.ascending
                if ascending
                else imgui.SortDirection.descending
            )
            # The first replaces the reset's default sort; the rest add to it.
            imgui.internal.table_set_column_sort_direction(
                column, direction, append_to_sort_specs=rank > 0
            )
