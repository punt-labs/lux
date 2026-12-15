"""ColumnPlan and ColumnCursor — how a columns group's children fill table rows."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Self

from imgui_bundle import imgui

__all__ = ["ColumnCursor", "ColumnPlan"]


@dataclass(frozen=True, slots=True)
class ColumnPlan:
    """The column count of each table row a columns group paints.

    ImGui aborts a table of 512 or more columns, so a group with more children
    than one row holds paints them as successive tables of at most ``limit``
    columns each. ``row_sizes`` lists the columns of each row, in paint order.
    """

    row_sizes: tuple[int, ...]

    @classmethod
    def of(cls, count: int, limit: int) -> Self:
        """Split ``count`` children into rows of at most ``limit`` columns."""
        full, rest = divmod(count, limit)
        return cls((limit,) * full + ((rest,) if rest else ()))

    @property
    def is_empty(self) -> bool:
        """Report whether there are no children, so no row to open."""
        return not self.row_sizes

    def row_of(self, index: int) -> int:
        """Return the row holding the child at ``index``."""
        return index // self.row_sizes[0]

    def starts_row(self, index: int) -> bool:
        """Report whether the child at ``index`` is the first of its row."""
        return index % self.row_sizes[0] == 0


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
        self._is_open = not self._plan.is_empty and self._open_row(0)
        return self._is_open

    def next_cell(self) -> bool:
        """Move to the next child's cell; report whether the child should paint."""
        index = self._index
        self._index += 1
        if index and self._plan.starts_row(index):
            self.close()
            self._is_open = self._open_row(self._plan.row_of(index))
        if self._is_open:
            imgui.table_next_column()
        return self._is_open

    def close(self) -> None:
        """End the open row's table, if one is open."""
        if self._is_open:
            imgui.end_table()
            self._is_open = False

    def _open_row(self, row: int) -> bool:
        return imgui.begin_table(
            f"{self._table_id}_{row}",
            self._plan.row_sizes[row],
            int(imgui.TableFlags_.sizing_stretch_same.value),
        )
