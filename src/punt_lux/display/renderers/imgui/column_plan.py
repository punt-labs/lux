"""How a columns group's children fill table rows and divide each row's width."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from imgui_bundle import imgui

from punt_lux.display.live_context import LiveContext
from punt_lux.display.renderers.imgui.column_sizing import ColumnSizing

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = ["Column", "ColumnCursor", "ColumnPlan", "ColumnRow"]

# A window's size is whole pixels, so a width may fall short by under one.
_ROUNDING = 0.5


@dataclass(frozen=True, slots=True)
class Column:
    """One table column: how it is sized and the width its child needs."""

    sizing: ColumnSizing
    need: float  # in text lines

    @property
    def share(self) -> float:
        """Return the column's weight when its own width is not being honoured."""
        return self.sizing.min_ems if self.sizing is ColumnSizing.OWN else self.need

    def declare(self, weight: float) -> None:
        """Declare the column on the open table, stretching by ``weight``."""
        if self.sizing is ColumnSizing.FIT:
            fit = int(imgui.TableColumnFlags_.width_fixed.value)
            imgui.table_setup_column("", fit, 0.0)
        else:
            stretch = int(imgui.TableColumnFlags_.width_stretch.value)
            imgui.table_setup_column("", stretch, weight)

    def declare_own_width(self) -> None:
        """Declare the column exactly as wide as its child needs."""
        fixed = int(imgui.TableColumnFlags_.width_fixed.value)
        width = math.ceil(self.need * imgui.get_text_line_height() - _ROUNDING)
        imgui.table_setup_column("", fixed, width)


@dataclass(frozen=True, slots=True)
class ColumnRow:
    """The columns of one table row, and how they divide its width.

    A table given the width its columns need is divided by those needs. A table
    given a room to fill is divided according to what the room holds: less than
    every need, each column takes its share, so one wide drawing cannot squeeze
    its neighbours to nothing; more, a drawing beside a widget that stretches
    keeps its own width and the rest goes to the others.
    """

    columns: tuple[Column, ...]

    def __len__(self) -> int:
        return len(self.columns)

    @property
    def need_ems(self) -> float:
        """Return the width, in text lines, the row's columns need between them."""
        return sum(column.need for column in self.columns)

    def declare(self, room: float) -> None:
        """Declare the columns on the open table.

        ``room`` is the width the table fills, or 0.0 when it was opened at the
        width its columns need.
        """
        sizings = {column.sizing for column in self.columns}
        if not room or ColumnSizing.OWN not in sizings:
            self._declare_by_need()
        elif room < self._least_width():
            self._declare_by_share()
        elif sizings & {ColumnSizing.STRETCH, ColumnSizing.FILL}:
            self._declare_own_widths()
        elif self._equal_shares_hold(room):
            self._declare_by_share()
        else:
            self._declare_by_need()

    def _declare_by_need(self) -> None:
        for column in self.columns:
            column.declare(column.need)

    def _declare_by_share(self) -> None:
        for column in self.columns:
            column.declare(column.share)

    def _declare_own_widths(self) -> None:
        for column in self.columns:
            if column.sizing is ColumnSizing.OWN:
                column.declare_own_width()
            else:
                column.declare(column.need)

    def _least_width(self) -> float:
        """Return the narrowest table that gives every column its need."""
        between = 2.0 * imgui.get_style().cell_padding.x * (len(self) - 1)
        return self.need_ems * imgui.get_text_line_height() + between - _ROUNDING

    def _equal_shares_hold(self, room: float) -> bool:
        """Report whether dividing ``room`` by share leaves every need met."""
        between = 2.0 * imgui.get_style().cell_padding.x * (len(self) - 1)
        unit = (room - between) / sum(column.share for column in self.columns)
        line = imgui.get_text_line_height()
        return all(
            column.need * line <= column.share * unit + _ROUNDING
            for column in self.columns
        )


@dataclass(frozen=True, slots=True)
class ColumnPlan:
    """The sizing of each column in each table row a columns group paints.

    ImGui aborts a table of 512 or more columns, so a group with more children
    than one row holds paints them as successive tables of at most ``limit``
    columns each. ``rows`` lists each row's column sizings, in paint order; every
    row but the last is full.
    """

    rows: tuple[ColumnRow, ...]

    @classmethod
    def of(
        cls,
        sizings: Sequence[ColumnSizing],
        limit: int,
        min_ems: Sequence[float] = (),
    ) -> Self:
        """Split the children's column sizings into rows of at most ``limit``.

        ``min_ems`` is each child's width need in text lines. Without it each
        column needs its sizing's default.
        """
        needs = min_ems or [sizing.min_ems for sizing in sizings]
        columns = tuple(map(Column, sizings, needs))
        return cls(
            tuple(
                ColumnRow(columns[start : start + limit])
                for start in range(0, len(columns), limit)
            )
        )

    @classmethod
    def for_renderers(cls, renderers: Sequence[object], limit: int) -> Self:
        """Plan the rows for the children's ``renderers``, sized as each declares."""
        return cls.of(
            [ColumnSizing.of(renderer) for renderer in renderers],
            limit,
            [ColumnSizing.min_ems_of(renderer) for renderer in renderers],
        )

    def outer_width(self, row: int) -> float:
        """Return the width to open ``row``'s table at: the room it has, or its need.

        A window sizing itself to its content offers no width to share out, so
        its columns would take a share of whatever it had last frame and never
        settle. While the window fits, the table asks for what its columns need;
        afterwards, and in any window of fixed size, it takes the room given
        (a zero width), and the row divides it. A tile's room comes from the
        layout, so there is always room to divide, whatever the frame's flags.
        """
        context = LiveContext()
        if context.is_in_tile or not context.is_fitting_content:
            return 0.0
        line = imgui.get_text_line_height()
        padding = 2.0 * imgui.get_style().cell_padding.x * len(self.rows[row])
        return self.rows[row].need_ems * line + padding

    @property
    def total_ems(self) -> float:
        """Return the widest row's width need, in text lines."""
        return max((row.need_ems for row in self.rows), default=0.0)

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
        row = self.rows[self.row_of(index)]
        return row.columns[index % len(self.rows[0])].sizing

    def enter_cell(self, index: int) -> None:
        """Move to the cell of the child at ``index``, sized as its column says."""
        imgui.table_next_column()
        if self.sizing_at(index) is ColumnSizing.FILL:
            # ImGui draws a widget at 65% of its column unless its width is set.
            imgui.set_next_item_width(-imgui.FLT_MIN)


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
        outer = self._plan.outer_width(row)
        # Read before the table opens: inside it, the room is one cell's.
        room = 0.0 if outer else imgui.get_content_region_avail().x
        self._is_open = imgui.begin_table(
            f"{self._table_id}_{row}",
            len(self._plan.rows[row]),
            int(imgui.TableFlags_.sizing_stretch_same.value),
            imgui.ImVec2(outer, 0.0),
        )
        if self._is_open:
            self._plan.rows[row].declare(room)

    def min_width_ems(self) -> float:
        """Return the width, in text lines, a content-fit window gives the group."""
        return self._plan.total_ems
