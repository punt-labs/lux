"""ColumnPlan and ColumnCursor — how a columns group's children fill table rows."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from imgui_bundle import imgui

from punt_lux.display.live_context import LiveContext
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
    needs: tuple[tuple[float, ...], ...] = ()

    @classmethod
    def of(
        cls,
        sizings: Sequence[ColumnSizing],
        limit: int,
        min_ems: Sequence[float] = (),
    ) -> Self:
        """Split the children's column sizings into rows of at most ``limit``.

        ``min_ems`` is each child's width need in text lines. A row's columns
        share its width in proportion to their needs. Without it each column
        needs its sizing's default.
        """
        needs = min_ems or [sizing.min_ems for sizing in sizings]
        return cls(cls._chunks(sizings, limit), cls._chunks(needs, limit))

    @staticmethod
    def _chunks[T](items: Sequence[T], limit: int) -> tuple[tuple[T, ...], ...]:
        """Split ``items`` into consecutive runs of at most ``limit``."""
        return tuple(
            tuple(items[start : start + limit]) for start in range(0, len(items), limit)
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
        (a zero width), so the columns share it in proportion to their needs.
        """
        if not self._window_fits_content():
            return 0.0
        line = imgui.get_text_line_height()
        padding = 2.0 * imgui.get_style().cell_padding.x * len(self.rows[row])
        return sum(self.needs[row]) * line + padding

    @staticmethod
    def _window_fits_content() -> bool:
        """Report whether the current window is sizing itself to its content."""
        window = LiveContext().current_window
        always = int(imgui.WindowFlags_.always_auto_resize.value)
        return window.auto_fit_frames_x > 0 or bool(window.flags & always)

    @property
    def total_ems(self) -> float:
        """Return the widest row's width need, in text lines."""
        return max(map(sum, self.needs), default=0.0)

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
        """Declare ``row``'s columns on the open table: fitted, or weighted by need."""
        fit = int(imgui.TableColumnFlags_.width_fixed.value)
        stretch = int(imgui.TableColumnFlags_.width_stretch.value)
        for sizing, need in zip(self.rows[row], self.needs[row], strict=True):
            if sizing is ColumnSizing.FIT:
                imgui.table_setup_column("", fit, 0.0)
            else:
                imgui.table_setup_column("", stretch, need)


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
            imgui.ImVec2(self._plan.outer_width(row), 0.0),
        )
        if self._is_open:
            self._plan.setup_columns(row)

    def min_width_ems(self) -> float:
        """Return the width, in text lines, a content-fit window gives the group."""
        return self._plan.total_ems
