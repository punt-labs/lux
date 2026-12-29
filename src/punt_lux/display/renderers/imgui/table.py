# pyright: reportUnknownMemberType=false, reportMissingModuleSource=false
"""ImGuiTableRenderer — the ImGui adapter for the ABC basic grid.

A ``LeafRenderer``: it paints one widget (the grid) and has no child elements, so
``LeafRenderer`` records its geometry and runs the shared tooltip pass around the
paint. The grid renders in a native ImGui scroll region (no pager); a real
Display-local sort reorders the *displayed* rows from ``table_get_sort_specs``;
and a ``single``/``multi`` selection rides ``begin_multi_select`` with the
int-``SelectionUserData`` ↔ ``row_id`` translation the ``TableRowSelection``
arbiter owns. The selection is Hub-authoritative, but the storage is seeded from
the ``TableSelectionArbiter``'s *effective* set, not the raw
``elem.selected_row_ids``: through the gesture-to-re-push window the arbiter holds
the fired picks so a rapid second gesture accumulates instead of dropping the
first. A genuine user change fires ``RowSelectionChanged`` for the Hub to record
and re-push.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, final

from imgui_bundle import imgui

from punt_lux.display.renderers.imgui.auto_fit_window import AutoFitWindow
from punt_lux.display.renderers.imgui.column_sizing import ColumnSizing
from punt_lux.display.renderers.imgui.leaf import LeafRenderer
from punt_lux.display.renderers.imgui.table_column_sync import TableColumnSync
from punt_lux.display.renderers.imgui.table_column_weights import ColumnWeights
from punt_lux.display.renderers.imgui.table_fit_width import FitWidthMemo, TableFitWidth
from punt_lux.display.renderers.imgui.table_height import TableHeight
from punt_lux.display.renderers.imgui.table_row_painter import Pair, TableRowPainter
from punt_lux.display.renderers.imgui.table_sort import TableSort
from punt_lux.wire.model.elements.table import TableElement

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.table_flags import TableFlags

__all__ = ["ImGuiTableRenderer"]

_STRETCH = int(imgui.TableColumnFlags_.width_stretch.value)
_FIXED = int(imgui.TableColumnFlags_.width_fixed.value)


@final
class ImGuiTableRenderer(LeafRenderer[TableElement]):
    """Paint a TableElement: native scroll, real sort, Hub-authoritative selection."""

    __slots__ = ()

    # Outlives the renderer, which is rebuilt every frame.
    _FITS: ClassVar[FitWidthMemo] = FitWidthMemo()

    def min_width_ems(self) -> float:
        """Return the width, in text lines, a column shows this whole table in."""
        return ColumnSizing.content_ems(self._whole_ems)

    def column_widths(self) -> tuple[float, float]:
        """Return the need, and the readable column a table that clips can be cut to."""
        return self.min_width_ems(), ColumnSizing.STRETCH.min_ems

    def _whole_ems(self) -> float:
        """Return the width, in text lines, that cuts no cell of the first 200 rows."""
        elem = self._elem
        if not elem.columns:
            return 0.0
        # The rows themselves, not a digest: an unchanged tuple compares at once.
        content = (elem.rows, elem.columns, elem.column_widths, elem.flags)
        width = self._FITS.width(elem, content, self._measure_whole)
        return width / imgui.get_text_line_height()

    def _measure_whole(self) -> float:
        elem = self._elem
        fit = TableFitWidth(elem.columns, elem.rows)
        return fit.stretched(self._weights(elem), sortable=elem.flags.sortable)

    def _paint_widget(self) -> None:
        """Paint the grid; fire ``RowSelectionChanged`` on a genuine user change."""
        elem = self._elem
        num_cols = len(elem.columns)
        if num_cols == 0:
            return
        table_id = f"##table_{elem.id}"
        sync = TableColumnSync(self._factory.widget_state.table_states, table_id)
        outer_size = imgui.ImVec2(
            self._outer_width(elem, sync), self._outer_height(elem)
        )
        is_new_table = not sync.is_known(table_id)
        if not imgui.begin_table(
            table_id, num_cols, self._table_flags(elem.flags), outer_size
        ):
            return
        try:
            sync.begin(elem.column_widths, elem.columns, is_new_table=is_new_table)
            self._setup_columns(elem)
            painter = TableRowPainter(
                self._factory.widget_state, elem.style, sortable=elem.flags.sortable
            )
            sync.header_row(painter.heading(elem.columns))
            pairs = self._ordered_pairs(elem, sync)
            if elem.selection_mode == "none":
                painter.paint_plain(pairs, num_cols)
            else:
                painter.paint_selectable(elem, pairs, num_cols)
            sync.measure_fit()
        finally:
            imgui.end_table()

    # -- table setup --------------------------------------------------------

    @staticmethod
    def _outer_width(elem: TableElement, sync: TableColumnSync) -> float:
        """Return the outer width: ``0`` fills the window; a fitted one wraps it.

        In a window that wraps its content, the width ImGui last measured the
        columns to need is used; before the first measurement it is estimated
        from the text.
        """
        if elem.column_widths or not AutoFitWindow.is_painting():
            return 0.0
        return sync.fit_width or TableFitWidth(elem.columns, elem.rows).pixels()

    def _outer_height(self, elem: TableElement) -> float:
        """Return the outer height: the requested one, cut to the rows when short."""
        line = imgui.get_text_line_height_with_spacing()
        requested = self._reserve_height(elem.scroll_reserve_lines, line)
        cell_pad = imgui.get_style().cell_padding.y
        text_line = imgui.get_text_line_height()
        return TableHeight(
            available=self._available_height(),
            header_height=self._header_height(elem, cell_pad),
            row_height=text_line + 2.0 * cell_pad,
            line_height=text_line,
            slack=2.0,
        ).outer(requested, elem.rows)

    @staticmethod
    def _available_height() -> float:
        """Return the height the table may take; ``0`` where none is on offer.

        A table cell is as tall as what it holds, so inside one the space left
        is only what the cell held last frame, and a table sized to it would
        never grow past that.
        """
        if imgui.table_get_column_count() > 0:
            return 0.0
        return imgui.get_content_region_avail().y

    @staticmethod
    def _header_height(elem: TableElement, cell_pad: float) -> float:
        """Return the header row's height: its tallest label, as ImGui measures it."""
        tallest = max(
            imgui.calc_text_size(name, hide_text_after_double_hash=True).y
            for name in elem.columns
        )
        return tallest + 2.0 * cell_pad

    @staticmethod
    def _table_flags(flags: TableFlags) -> int:
        """Return the ImGui table flags — the grid flags plus native scroll.

        ImGui's own saved settings are off: they keep a sort by column index, and
        Lux keeps the widths and sort itself, by label, so a rebuilt table must
        not come back with ImGui's old index-based sort.
        """
        value = int(imgui.TableFlags_.scroll_y.value) | int(
            imgui.TableFlags_.no_saved_settings.value
        )
        if flags.borders:
            value |= int(imgui.TableFlags_.borders.value)
        if flags.row_bg:
            value |= int(imgui.TableFlags_.row_bg.value)
        if flags.resizable:
            value |= int(imgui.TableFlags_.resizable.value)
        if flags.sortable:
            value |= int(imgui.TableFlags_.sortable.value)
        return value

    @staticmethod
    def _reserve_height(reserve_lines: int, line_height: float) -> float:
        """Return the table's outer height for ``begin_table``.

        ``0`` means take the available height. A positive ``reserve_lines`` yields
        a *negative* height — ImGui reads that as available-minus-reserve — so the
        scroll region stops that many text lines short, leaving a following
        sibling (a detail panel) visible under the grid.
        """
        if reserve_lines <= 0:
            return 0.0
        return -reserve_lines * line_height

    def _setup_columns(self, elem: TableElement) -> None:
        """Declare each column: stretched by weight, or fitted to its content.

        Explicit ``column_widths`` win; otherwise the weights are proportioned to
        the widest cell text per column so an id column is not stretched as wide
        as a title, sparing the user a manual resize. In a window that wraps its
        content and with no explicit widths, a stretch column would hold the window
        at the width it already has, so each column fits its widest cell instead.
        """
        if not elem.column_widths and AutoFitWindow.is_painting():
            for name in elem.columns:
                imgui.table_setup_column(name, _FIXED, 0.0)
        else:
            self._setup_stretch_columns(elem)
        imgui.table_setup_scroll_freeze(0, 1)  # keep the header row visible

    def _setup_stretch_columns(self, elem: TableElement) -> None:
        """Declare each column with its stretch weight."""
        for name, weight in zip(elem.columns, self._weights(elem), strict=True):
            imgui.table_setup_column(name, _STRETCH, weight)

    @staticmethod
    def _weights(elem: TableElement) -> tuple[float, ...]:
        """Return one stretch weight per column: the sender's, or by content."""
        widths = elem.column_widths or ColumnWeights().for_content(
            elem.columns, elem.rows
        )
        count = len(elem.columns)
        return (*widths[:count], *(1.0,) * (count - len(widths)))

    # -- sort ---------------------------------------------------------------

    def _ordered_pairs(self, elem: TableElement, sync: TableColumnSync) -> list[Pair]:
        """Return ``(row_id, row)`` pairs in the current Display-local sort order."""
        pairs: list[Pair] = [(elem.row_id(row), row) for row in elem.rows]
        if not elem.flags.sortable:
            return pairs
        specs = sync.record_sort(elem.columns)
        return TableSort().order(pairs, specs) if specs else pairs
