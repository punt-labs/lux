"""ColumnPlan and ColumnCursor — how a columns group's children fill table rows."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from imgui_bundle import imgui

from punt_lux.display.renderers.imgui.column_sizing import ColumnSizing

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = ["ColumnCursor", "ColumnPlan"]


@dataclass(frozen=True, slots=True)
class ColumnPlan:
    """The sizing of each column in each table row a columns group paints.

    ImGui aborts a table of 512 or more columns, so a group with more children
    than one row holds paints them as successive tables of at most ``limit``
    columns each. ``rows`` lists each row's column sizings, in paint order; every
    row but the last is full.
    """

    rows: tuple[tuple[ColumnSizing, ...], ...]

    @classmethod
    def of(cls, sizings: Sequence[ColumnSizing], limit: int) -> Self:
        """Split the children's column sizings into rows of at most ``limit``."""
        return cls(
            tuple(
                tuple(sizings[start : start + limit])
                for start in range(0, len(sizings), limit)
            )
        )

    @property
    def is_empty(self) -> bool:
        """Report whether there are no children, so no row to open."""
        return not self.rows

    def row_of(self, index: int) -> int:
        """Return the row holding the child at ``index``."""
        return index // len(self.rows[0])

    def starts_row(self, index: int) -> bool:
        """Report whether the child at ``index`` is the first of its row."""
        return index % len(self.rows[0]) == 0

    def sizing_at(self, index: int) -> ColumnSizing:
        """Return the column sizing of the child at ``index``."""
        return self.rows[self.row_of(index)][index % len(self.rows[0])]

    def enter_cell(self, index: int) -> None:
        """Move to the cell of the child at ``index``, sized as its column says."""
        imgui.table_next_column()
        if self.sizing_at(index) is ColumnSizing.FILL:
            # ImGui draws a widget at 65% of its column unless its width is set.
            imgui.set_next_item_width(-imgui.FLT_MIN)

    def setup_columns(self, row: int) -> None:
        """Declare ``row``'s columns on the open table: fitted or equal-weight."""
        fit = int(imgui.TableColumnFlags_.width_fixed.value)
        stretch = int(imgui.TableColumnFlags_.width_stretch.value)
        for sizing in self.rows[row]:
            if sizing is ColumnSizing.FIT:
                imgui.table_setup_column("", fit, 0.0)
            else:
                imgui.table_setup_column("", stretch, 1.0)


class ColumnCursor:
    """Walk a :class:`ColumnPlan`, owning the ImGui table of the current row.

    ``open`` opens the first row; each ``next_cell`` closes a finished row's table,
    opens the next row's, and moves to the next cell. A table ImGui declines to
    open (clipped out of view) leaves its row's children unpainted.
    """

    _plan: ColumnPlan
    _table_id: str
    _index: int
    _is_open: bool

    def __new__(cls, plan: ColumnPlan, table_id: str) -> Self:
        self = super().__new__(cls)
        self._plan = plan
        self._table_id = table_id
        self._index = 0
        self._is_open = False
        return self

    def open(self) -> bool:
        """Start at the first child, opening the first row; report if it opened."""
        self._index = 0
        self._is_open = False
        if not self._plan.is_empty:
            self._open_row(0)
        return self._is_open

    def next_cell(self) -> bool:
        """Move to the next child's cell; report whether the child should paint."""
        index = self._index
        self._index += 1
        if index and self._plan.starts_row(index):
            self.close()
            self._open_row(self._plan.row_of(index))
        if self._is_open:
            self._plan.enter_cell(index)
        return self._is_open

    def close(self) -> None:
        """End the open row's table, if one is open."""
        if self._is_open:
            # Marked closed first: an ``end_table`` that raises is not retried.
            self._is_open = False
            imgui.end_table()

    def _open_row(self, row: int) -> None:
        # The table counts as open the moment ImGui begins it, so a column setup
        # that raises still leaves a table ``close`` can end.
        self._is_open = imgui.begin_table(
            f"{self._table_id}_{row}",
            len(self._plan.rows[row]),
            int(imgui.TableFlags_.sizing_stretch_same.value),
        )
        if self._is_open:
            self._plan.setup_columns(row)
