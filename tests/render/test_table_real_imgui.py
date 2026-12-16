"""The table adapter against real ImGui: alignment, colour, widths, short-table height.

Nothing here stubs ImGui. A headless context steps real frames; what is read back
is what ImGui itself reports — item rectangles, the pushed text colour, the
cell width a column was given, and whether the table's scroll region has
anything to scroll.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import pytest
from imgui_bundle import imgui

from punt_lux.display.markdown_links import MarkdownLinks
from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
from punt_lux.display.renderers.imgui.table import ImGuiTableRenderer
from punt_lux.display.renderers.imgui.table_cell_painter import CellPainter
from punt_lux.display.renderers.imgui.table_row_painter import TableRowPainter
from punt_lux.display.replica.popup_ledger import PopupLedger
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.display.texture_cache import TextureCache
from punt_lux.wire.model.agent_factory import agent_element_factory
from punt_lux.wire.model.elements.table import TableElement
from punt_lux.wire.model.elements.table_flags import TableFlags
from punt_lux.wire.model.elements.table_style import Align, CellStyle, TableStyle

if TYPE_CHECKING:
    from collections.abc import Callable

_RED = (1.0, 0.0, 0.0, 1.0)


def _in_table(body: Callable[[], None]) -> None:
    """Run ``body`` in the first cell of a two-column table."""
    if imgui.begin_table("t", 2):
        imgui.table_setup_column("a")
        imgui.table_setup_column("b")
        imgui.table_next_row()
        imgui.table_next_column()
        body()
        imgui.end_table()


def _text_left_edge(
    frame: Callable[[Callable[[], None]], None], align: Align, text: str
) -> float:
    """Paint ``text`` in column 0 aligned ``align``; return the left x of its item."""
    painter = CellPainter(TableStyle(column_align=(align,)))
    edge: list[float] = []

    def body() -> None:
        with painter.styled("r", 0, text):
            imgui.text(text)
        edge.append(imgui.get_item_rect_min().x)

    frame(lambda: _in_table(body))
    return edge[0]


def _table_for(widths: tuple[float, ...]) -> TableElement:
    """Return the two-column resizable table the re-show tests draw."""
    return TableElement(
        id="t",
        columns=("A", "B"),
        rows=(("x", "y"),),
        column_widths=widths,
        flags=TableFlags.from_wire(["resizable"]),
    )


def _renderer(
    elem: TableElement, state: WidgetState | None = None
) -> ImGuiTableRenderer:
    factory = MagicMock()
    factory.widget_state = state if state is not None else WidgetState(TableStates())
    return ImGuiTableRenderer(elem, cast("ImGuiRendererFactory", factory))


class TestAlignment:
    def test_right_align_moves_the_text_toward_the_column_edge(
        self, frame: Callable[[Callable[[], None]], None]
    ) -> None:
        left = _text_left_edge(frame, "left", "42")
        center = _text_left_edge(frame, "center", "42")
        right = _text_left_edge(frame, "right", "42")
        assert right > center > left

    def test_right_aligned_text_ends_at_the_column_content_edge(
        self, frame: Callable[[Callable[[], None]], None]
    ) -> None:
        painter = CellPainter(TableStyle(column_align=("right",)))
        measured: dict[str, float] = {}

        def body() -> None:
            right_edge = imgui.get_cursor_screen_pos().x + (
                imgui.get_content_region_avail().x
            )
            with painter.styled("r", 0, "42"):
                imgui.text("42")
            measured["gap"] = right_edge - imgui.get_item_rect_max().x

        frame(lambda: _in_table(body))
        assert abs(measured["gap"]) < 1.0

    def test_text_wider_than_the_column_does_not_move_left_of_it(
        self, frame: Callable[[Callable[[], None]], None]
    ) -> None:
        wide = "x" * 400
        left = _text_left_edge(frame, "left", wide)
        assert _text_left_edge(frame, "right", wide) == left


class TestColor:
    def _pushed_text_color(
        self, frame: Callable[[Callable[[], None]], None], style: TableStyle
    ) -> tuple[float, ...]:
        painter = CellPainter(style)
        seen: list[tuple[float, ...]] = []

        def body() -> None:
            with painter.styled("r", 0, "x"):
                c = imgui.get_style_color_vec4(imgui.Col_.text)
                seen.append((c.x, c.y, c.z, c.w))

        frame(lambda: _in_table(body))
        return seen[0]

    def test_a_cell_colour_is_the_text_colour_inside_the_cell(
        self, frame: Callable[[Callable[[], None]], None]
    ) -> None:
        style = TableStyle(cell_styles=(CellStyle("r", 0, color="#FF0000"),))
        assert self._pushed_text_color(frame, style) == _RED

    def test_a_column_colour_is_the_text_colour_inside_the_column(
        self, frame: Callable[[Callable[[], None]], None]
    ) -> None:
        style = TableStyle(column_colors=("#FF0000",))
        assert self._pushed_text_color(frame, style) == _RED

    def test_a_cell_colour_wins_over_its_column(
        self, frame: Callable[[Callable[[], None]], None]
    ) -> None:
        style = TableStyle(
            column_colors=("#00FF00",),
            cell_styles=(CellStyle("r", 0, color="#FF0000"),),
        )
        assert self._pushed_text_color(frame, style) == _RED

    def test_the_colour_is_popped_after_the_cell(
        self, frame: Callable[[Callable[[], None]], None]
    ) -> None:
        painter = CellPainter(TableStyle(column_colors=("#FF0000",)))
        after: list[tuple[float, ...]] = []
        default: list[tuple[float, ...]] = []

        def body() -> None:
            c0 = imgui.get_style_color_vec4(imgui.Col_.text)
            default.append((c0.x, c0.y, c0.z, c0.w))
            with painter.styled("r", 0, "x"):
                pass
            c1 = imgui.get_style_color_vec4(imgui.Col_.text)
            after.append((c1.x, c1.y, c1.z, c1.w))

        frame(lambda: _in_table(body))
        assert after == default

    def test_a_cell_background_sets_the_cell_background(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        calls: list[tuple[object, int]] = []
        real = imgui.table_set_bg_color

        def spy(target: imgui.TableBgTarget_, color: int) -> None:
            calls.append((target, color))
            real(target, color)

        monkeypatch.setattr(imgui, "table_set_bg_color", spy)
        painter = CellPainter(
            TableStyle(cell_styles=(CellStyle("r", 0, bg="#FF0000"),))
        )

        def body() -> None:
            with painter.styled("r", 0, "x"):
                imgui.text("x")

        frame(lambda: _in_table(body))
        expected = imgui.get_color_u32(imgui.ImVec4(*_RED))
        assert calls == [(imgui.TableBgTarget_.cell_bg, expected)]


class TestWidths:
    @staticmethod
    def _cell_widths(
        frame: Callable[[Callable[[], None]], None],
        widths: tuple[float, ...],
        monkeypatch: pytest.MonkeyPatch,
    ) -> tuple[float, float]:
        """Show the table for two frames; return each column's content width."""
        seen: list[tuple[float, float]] = []

        def paint_plain(self: TableRowPainter, pairs: object, num_cols: int) -> None:
            imgui.table_next_row()
            imgui.table_next_column()
            first = imgui.get_content_region_avail().x
            imgui.table_next_column()
            seen.append((first, imgui.get_content_region_avail().x))

        monkeypatch.setattr(TableRowPainter, "paint_plain", paint_plain)
        elem = TableElement(
            id="t",
            columns=("A", "B"),
            rows=(("x", "y"),),
            column_widths=widths,
        )
        for _ in range(2):
            frame(_renderer(elem)._paint_widget)
        return seen[-1]

    def test_new_widths_apply_when_the_table_is_shown_again(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        first = self._cell_widths(frame, (1.0, 1.0), monkeypatch)
        second = self._cell_widths(frame, (1.0, 3.0), monkeypatch)
        assert first[1] / first[0] == pytest.approx(1.0, rel=0.1)
        assert second[1] / second[0] == pytest.approx(3.0, rel=0.2)


class TestWidthChangesKeepTheTable:
    """A width change re-initialises the columns once; the sort survives it."""

    @staticmethod
    def _show(
        frame: Callable[[Callable[[], None]], None],
        steps: list[tuple[float, ...]],
        monkeypatch: pytest.MonkeyPatch,
    ) -> tuple[list[float], list[tuple[int, bool]]]:
        """Show each width set for three frames, sorting column 1 on the second.

        Returns each frame's column-1/column-0 width ratio and the sort ImGui
        reported that frame, as ``(column, ascending)``.
        """
        ratios: list[float] = []
        sorts: list[tuple[int, bool]] = []

        def paint_plain(self: TableRowPainter, pairs: object, num_cols: int) -> None:
            imgui.table_next_row()
            imgui.table_next_column()
            first = imgui.get_content_region_avail().x
            imgui.table_next_column()
            ratios.append(imgui.get_content_region_avail().x / first)
            specs = cast("imgui.TableSortSpecs | None", imgui.table_get_sort_specs())
            if len(ratios) == 2:
                imgui.internal.table_set_column_sort_direction(
                    1, imgui.SortDirection.descending, False
                )
            sorts.append(
                (
                    specs.get_specs(0).column_index,
                    int(specs.get_specs(0).sort_direction)
                    == int(imgui.SortDirection.ascending),
                )
                if specs is not None and specs.specs_count
                else (-1, True)
            )

        monkeypatch.setattr(TableRowPainter, "paint_plain", paint_plain)
        tables = TableStates()
        state = WidgetState(tables)
        for widths in steps:
            elem = TableElement(
                id="t",
                columns=("A", "B"),
                rows=(("x", "y"),),
                column_widths=widths,
                flags=TableFlags.from_wire(["sortable", "resizable"]),
            )
            for _ in range(3):
                frame(_renderer(elem, state)._paint_widget)
        return ratios, sorts

    def test_a_width_change_applies_and_keeps_the_sort(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        ratios, sorts = self._show(frame, [(1.0, 1.0), (1.0, 3.0)], monkeypatch)
        assert ratios[2] == pytest.approx(1.0, rel=0.1)
        assert ratios[-1] == pytest.approx(3.0, rel=0.2)
        assert sorts[-1] == (1, False)

    def test_removing_the_widths_fits_the_columns_once_and_keeps_the_sort(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        ratios, sorts = self._show(frame, [(1.0, 5.0), ()], monkeypatch)
        assert ratios[2] == pytest.approx(5.0, rel=0.2)
        assert ratios[-1] != pytest.approx(5.0, rel=0.2)
        assert sorts[-1] == (1, False)

    def test_unchanged_widths_do_not_reset_the_table(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        ratios, sorts = self._show(frame, [(1.0, 3.0), (1.0, 3.0)], monkeypatch)
        assert sorts[-1] == (1, False)
        assert ratios[-1] == pytest.approx(ratios[2], rel=0.01)


class TestSortSurvivesAColumnShrink:
    def test_a_saved_sort_on_a_dropped_column_is_discarded(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def paint_nothing(_self: TableRowPainter, _pairs: object, _cols: int) -> None:
            return

        monkeypatch.setattr(TableRowPainter, "paint_plain", paint_nothing)
        tables = TableStates()
        state = WidgetState(tables)
        flags = TableFlags.from_wire(["sortable", "resizable"])
        four = TableElement(
            id="t",
            columns=("A", "B", "C", "D"),
            rows=(("a", "b", "c", "d"),),
            column_widths=(1.0, 1.0, 1.0, 1.0),
            flags=flags,
        )
        for _ in range(2):
            frame(_renderer(four, state)._paint_widget)
        frame(
            lambda: tables.state_for(
                imgui.get_id("##table_t"), imgui.get_frame_count()
            ).save_sort(((3, False),), ("a", "b", "c", "d"))
        )
        three = TableElement(
            id="t",
            columns=("A", "B", "C"),
            rows=(("a", "b", "c"),),
            column_widths=(1.0, 2.0, 1.0),
            flags=flags,
        )
        for _ in range(3):
            frame(_renderer(three, state)._paint_widget)


class TestShortTable:
    @staticmethod
    def _scroll_and_height(
        frame: Callable[[Callable[[], None]], None], row_count: int, reserve: int = 0
    ) -> tuple[float, float]:
        """Return ``(scroll_max_y, outer_height)`` for a ``row_count``-row table."""
        elem = TableElement(
            id="t",
            columns=("A",),
            rows=tuple((str(i),) for i in range(row_count)),
            scroll_reserve_lines=reserve,
        )
        out: list[tuple[float, float]] = []

        def body() -> None:
            renderer = _renderer(elem)
            height = renderer._outer_height(elem)
            if imgui.begin_table(
                "##x", 1, imgui.TableFlags_.scroll_y.value, imgui.ImVec2(0.0, height)
            ):
                imgui.table_setup_column("A")
                imgui.table_setup_scroll_freeze(0, 1)
                imgui.table_headers_row()
                TableRowPainter(WidgetState(TableStates())).paint_plain(
                    [(str(i), (str(i),)) for i in range(row_count)], 1
                )
                out.append((imgui.get_scroll_max_y(), height))
                imgui.end_table()

        frame(body)
        frame(body)
        return out[-1]

    def test_a_short_table_is_no_taller_than_its_rows(
        self, frame: Callable[[Callable[[], None]], None]
    ) -> None:
        _, height = self._scroll_and_height(frame, 3)
        assert 0.0 < height < 150.0

    def test_a_short_table_has_nothing_to_scroll(
        self, frame: Callable[[Callable[[], None]], None]
    ) -> None:
        scroll, _ = self._scroll_and_height(frame, 3)
        assert scroll == 0.0

    def test_a_short_table_with_a_reserve_is_still_sized_to_its_rows(
        self, frame: Callable[[Callable[[], None]], None]
    ) -> None:
        _, height = self._scroll_and_height(frame, 3, reserve=2)
        assert 0.0 < height < 150.0

    def test_a_long_table_keeps_the_requested_height(
        self, frame: Callable[[Callable[[], None]], None]
    ) -> None:
        scroll, height = self._scroll_and_height(frame, 500)
        assert height == 0.0
        assert scroll > 0.0


class TestTableStateOwnership:
    """A table's saved state belongs to the table, not to a user element id."""

    def test_retiring_a_sibling_named_like_a_slot_keeps_the_resized_widths(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        ratios: list[float] = []

        def paint_plain(self: TableRowPainter, pairs: object, num_cols: int) -> None:
            imgui.table_next_row()
            imgui.table_next_column()
            first = imgui.get_content_region_avail().x
            imgui.table_next_column()
            ratios.append(imgui.get_content_region_avail().x / first)

        real_headers_row = imgui.table_headers_row

        def headers_row_after_a_drag() -> None:
            # A drag-resize lands between column setup and the first row.
            if len(ratios) == 2:
                imgui.internal.table_set_column_width(0, 100.0)
            real_headers_row()

        monkeypatch.setattr(imgui, "table_headers_row", headers_row_after_a_drag)
        monkeypatch.setattr(TableRowPainter, "paint_plain", paint_plain)
        tables = TableStates()
        state = WidgetState(tables)
        elem = TableElement(
            id="scores",
            columns=("A", "B"),
            rows=(("x", "y"),),
            column_widths=(1.0, 1.0),
            flags=TableFlags.from_wire(["resizable"]),
        )
        for _ in range(4):
            frame(_renderer(elem, state)._paint_widget)
        resized = ratios[-1]
        assert resized != pytest.approx(1.0, rel=0.1)
        state.discard_for("scores:table_widths")
        for _ in range(3):
            frame(_renderer(elem, state)._paint_widget)
        assert ratios[-1] == pytest.approx(resized, rel=0.01)

    def test_dropping_the_widget_state_without_widths_keeps_the_resized_columns(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        ratios: list[float] = []

        def paint_plain(self: TableRowPainter, pairs: object, num_cols: int) -> None:
            imgui.table_next_row()
            imgui.table_next_column()
            first = imgui.get_content_region_avail().x
            imgui.table_next_column()
            ratios.append(imgui.get_content_region_avail().x / first)

        real_headers_row = imgui.table_headers_row

        def headers_row_after_a_drag() -> None:
            if len(ratios) == 2:
                imgui.internal.table_set_column_width(0, 100.0)
            real_headers_row()

        monkeypatch.setattr(imgui, "table_headers_row", headers_row_after_a_drag)
        monkeypatch.setattr(TableRowPainter, "paint_plain", paint_plain)
        elem = TableElement(
            id="report",
            columns=("A", "B"),
            rows=(("x", "y"),),
            flags=TableFlags.from_wire(["resizable"]),
        )
        tables = TableStates()
        state = WidgetState(tables)
        for _ in range(4):
            frame(_renderer(elem, state)._paint_widget)
        resized = ratios[-1]
        assert resized != pytest.approx(ratios[0], rel=0.1)
        tables = TableStates()
        state = WidgetState(tables)
        for _ in range(3):
            frame(_renderer(elem, state)._paint_widget)
        assert ratios[-1] == pytest.approx(resized, rel=0.01)

    def test_dropping_the_widget_state_with_widths_keeps_columns_and_sort(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        ratios: list[float] = []
        sorts: list[tuple[int, bool]] = []
        frame_no = [0]

        def paint_plain(self: TableRowPainter, pairs: object, num_cols: int) -> None:
            imgui.table_next_row()
            imgui.table_next_column()
            first = imgui.get_content_region_avail().x
            imgui.table_next_column()
            ratios.append(imgui.get_content_region_avail().x / first)
            specs = cast("imgui.TableSortSpecs | None", imgui.table_get_sort_specs())
            sorts.append(
                (
                    specs.get_specs(0).column_index,
                    int(specs.get_specs(0).sort_direction)
                    == int(imgui.SortDirection.ascending),
                )
                if specs is not None and specs.specs_count
                else (-1, True)
            )

        real_headers_row = imgui.table_headers_row
        real_freeze = imgui.table_setup_scroll_freeze

        def freeze_after_a_drag(cols: int, rows: int) -> None:
            # A drag lands after column setup, before the layout locks.
            if frame_no[0] == 3:
                imgui.internal.table_set_column_width(0, 100.0)
            real_freeze(cols, rows)

        def headers_row_with_a_click() -> None:
            real_headers_row()
            if frame_no[0] == 3:
                imgui.internal.table_set_column_sort_direction(
                    1, imgui.SortDirection.descending, False
                )

        monkeypatch.setattr(imgui, "table_setup_scroll_freeze", freeze_after_a_drag)
        monkeypatch.setattr(imgui, "table_headers_row", headers_row_with_a_click)
        monkeypatch.setattr(TableRowPainter, "paint_plain", paint_plain)
        elem = TableElement(
            id="report",
            columns=("A", "B"),
            rows=(("x", "y"),),
            column_widths=(1.0, 1.0),
            flags=TableFlags.from_wire(["sortable", "resizable"]),
        )
        tables = TableStates()
        state = WidgetState(tables)
        for _ in range(5):
            frame_no[0] += 1
            frame(_renderer(elem, state)._paint_widget)
        resized = ratios[-1]
        assert resized != pytest.approx(ratios[0], rel=0.1)
        assert sorts[-1] == (1, False)
        state = WidgetState(TableStates())  # the record is lost; ImGui keeps the table
        for _ in range(3):
            frame_no[0] += 1
            frame(_renderer(elem, state)._paint_widget)
        assert ratios[-1] == pytest.approx(resized, rel=0.01)
        assert sorts[-1] == (1, False)


class TestReshowingAResizableTable:
    """The Display's factory outlives a scene's widget state; ImGui keeps the table."""

    @staticmethod
    def _show_twice(
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
        first: tuple[float, ...],
        second: tuple[float, ...],
        *,
        drag_between: bool,
    ) -> tuple[float, float]:
        """Show ``first``, drop the scene's widget state, show ``second``."""
        ratios: list[float] = []
        phase = ["first"]

        def paint_plain(self: TableRowPainter, pairs: object, num_cols: int) -> None:
            imgui.table_next_row()
            imgui.table_next_column()
            width = imgui.get_content_region_avail().x
            imgui.table_next_column()
            ratios.append(imgui.get_content_region_avail().x / width)

        real_freeze = imgui.table_setup_scroll_freeze

        def freeze_after_a_drag(cols: int, rows: int) -> None:
            # A drag lands after column setup, before the layout locks.
            if drag_between and phase[0] == "drag":
                imgui.internal.table_set_column_width(0, 100.0)
            real_freeze(cols, rows)

        monkeypatch.setattr(imgui, "table_setup_scroll_freeze", freeze_after_a_drag)
        monkeypatch.setattr(TableRowPainter, "paint_plain", paint_plain)
        tables = TableStates()

        def show(widths: tuple[float, ...]) -> None:
            elem = TableElement(
                id="t",
                columns=("A", "B"),
                rows=(("x", "y"),),
                column_widths=widths,
                flags=TableFlags.from_wire(["resizable"]),
            )
            for _ in range(3):
                frame(_renderer(elem, WidgetState(tables))._paint_widget)

        show(first)
        phase[0] = "drag"
        frame(_renderer(_table_for(first), WidgetState(tables))._paint_widget)
        phase[0] = "after"
        before = ratios[-1]
        show(second)
        return before, ratios[-1]

    def test_new_widths_apply_after_the_scene_state_is_dropped(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _, after = self._show_twice(
            frame, monkeypatch, (1.0, 1.0), (1.0, 3.0), drag_between=False
        )
        assert after == pytest.approx(3.0, rel=0.2)

    def test_unchanged_widths_keep_the_viewers_resize_after_the_state_is_dropped(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        before, after = self._show_twice(
            frame, monkeypatch, (1.0, 1.0), (1.0, 1.0), drag_between=True
        )
        assert before != pytest.approx(1.0, rel=0.1)
        assert after == pytest.approx(before, rel=0.01)


class TestHeaderClickDuringAWidthChange:
    """A header click is user input: a width reset never overwrites it."""

    @staticmethod
    def _sorts_after(
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
        clicks: dict[int, tuple[int, bool]],
    ) -> tuple[int, bool]:
        """Show widths (1,1) for 3 frames then (1,3) for 3; return the last sort.

        ``clicks`` maps a frame number to a ``(column, ascending)`` header click
        landing inside that frame's header row.
        """
        frame_no = [0]
        seen: list[tuple[int, bool]] = []
        real_headers_row = imgui.table_headers_row

        def headers_row_with_clicks() -> None:
            real_headers_row()
            if frame_no[0] in clicks:
                column, ascending = clicks[frame_no[0]]
                direction = (
                    imgui.SortDirection.ascending
                    if ascending
                    else imgui.SortDirection.descending
                )
                imgui.internal.table_set_column_sort_direction(column, direction, False)

        def paint_plain(self: TableRowPainter, pairs: object, num_cols: int) -> None:
            specs = cast("imgui.TableSortSpecs | None", imgui.table_get_sort_specs())
            if specs is not None and specs.specs_count:
                spec = specs.get_specs(0)
                seen.append(
                    (
                        spec.column_index,
                        int(spec.sort_direction) == int(imgui.SortDirection.ascending),
                    )
                )

        monkeypatch.setattr(imgui, "table_headers_row", headers_row_with_clicks)
        monkeypatch.setattr(TableRowPainter, "paint_plain", paint_plain)
        tables = TableStates()
        state = WidgetState(tables)
        for widths in ((1.0, 1.0), (1.0, 3.0)):
            elem = TableElement(
                id="t",
                columns=("A", "B"),
                rows=(("x", "y"),),
                column_widths=widths,
                flags=TableFlags.from_wire(["sortable", "resizable"]),
            )
            for _ in range(3):
                frame_no[0] += 1
                frame(_renderer(elem, state)._paint_widget)
        return seen[-1]

    def test_a_click_on_the_frame_the_reset_takes_effect_wins(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Frame 3 sorts column 1; frame 4 arms the reset; frame 5 is the frame the
        # reset takes effect, and the click lands in it.
        sort = self._sorts_after(frame, monkeypatch, {3: (0, False), 5: (1, True)})
        assert sort == (1, True)

    def test_a_click_on_the_frame_that_arms_the_reset_is_kept(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        sort = self._sorts_after(frame, monkeypatch, {3: (1, False), 4: (0, True)})
        assert sort == (0, True)


class TestTallHeader:
    def test_a_short_table_with_a_multiline_header_has_nothing_to_scroll(
        self, frame: Callable[[Callable[[], None]], None]
    ) -> None:
        elem = TableElement(
            id="t",
            columns=("Name\nand\nkind", "Score"),
            rows=(("a", "1"), ("b", "2")),
        )
        out: list[float] = []

        def body() -> None:
            height = _renderer(elem)._outer_height(elem)
            if imgui.begin_table(
                "##x", 2, imgui.TableFlags_.scroll_y.value, imgui.ImVec2(0.0, height)
            ):
                for name in elem.columns:
                    imgui.table_setup_column(name)
                imgui.table_setup_scroll_freeze(0, 1)
                imgui.table_headers_row()
                TableRowPainter(WidgetState(TableStates())).paint_plain(
                    [(elem.row_id(row), row) for row in elem.rows], 2
                )
                out.append(imgui.get_scroll_max_y())
                imgui.end_table()

        frame(body)
        frame(body)
        assert out[-1] == 0.0


class TestAlignedMultilineRowHitbox:
    @pytest.mark.parametrize(
        ("align", "col0", "col1", "line"),
        [
            ("right", "one\ntwo\nthree", "x", 2.5),
            ("right", "a", "one\ntwo\nthree", 2.5),
            ("right", "one\ntwo", "1\n2\n3\n4", 3.5),
            ("left", "a", "one\ntwo\nthree", 2.5),
            ("left", "one\ntwo", "1\n2\n3\n4", 3.5),
        ],
    )
    def test_a_click_on_a_lower_line_of_the_row_selects_it(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
        align: Align,
        col0: str,
        col1: str,
        line: float,
    ) -> None:
        origins: list[imgui.ImVec2] = []
        clicked: list[str] = []
        real_selectable = imgui.selectable

        def spy_selectable(
            label: str, selected: bool, flags: int, size: imgui.ImVec2
        ) -> tuple[bool, bool]:
            origins.append(imgui.get_cursor_screen_pos())
            return real_selectable(label, selected, flags, size)

        def spy_fire(
            self: TableRowPainter,
            elem: object,
            display_ids: object,
            seed: object,
            storage: object,
            io: object,
            arbiter: object,
            clicked_id: str,
        ) -> None:
            if clicked_id:
                clicked.append(clicked_id)

        monkeypatch.setattr(imgui, "selectable", spy_selectable)
        monkeypatch.setattr(TableRowPainter, "_fire_if_changed", spy_fire)
        elem = TableElement(
            id="t",
            columns=("Name", "B"),
            rows=((col0, col1),),
            selection_mode="single",
            style=TableStyle(column_align=(align,)),
        )
        tables = TableStates()
        state = WidgetState(tables)
        frame(_renderer(elem, state)._paint_widget)
        frame(_renderer(elem, state)._paint_widget)
        height = imgui.get_text_line_height()
        last_line = imgui.ImVec2(origins[-1].x + 1.0, origins[-1].y + line * height)
        io = imgui.get_io()
        io.add_mouse_pos_event(last_line.x, last_line.y)
        frame(_renderer(elem, state)._paint_widget)
        io.add_mouse_button_event(0, True)
        frame(_renderer(elem, state)._paint_widget)
        io.add_mouse_button_event(0, False)
        frame(_renderer(elem, state)._paint_widget)
        assert clicked


class TestSortFollowsTheColumnLabel:
    """A saved sort belongs to a column, not to the index that column once had."""

    @staticmethod
    def _sort_after_the_columns_change(
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
        after: tuple[str, ...],
        widths: tuple[float, ...] | None = None,
        columns: tuple[str, ...] = ("A", "B", "C", "Status"),
        capacity: int = 256,
        evict_between: bool = False,
    ) -> tuple[int, bool]:
        """Click "Status" (column 3) to sort it, then show ``after``.

        ``widths`` is declared throughout; ``None`` declares even widths first,
        then changes them with the columns.
        """
        seen: list[tuple[int, bool]] = []

        def paint_plain(self: TableRowPainter, pairs: object, num_cols: int) -> None:
            specs = cast("imgui.TableSortSpecs | None", imgui.table_get_sort_specs())
            seen.append(
                (
                    specs.get_specs(0).column_index,
                    int(specs.get_specs(0).sort_direction)
                    == int(imgui.SortDirection.ascending),
                )
                if specs is not None and specs.specs_count
                else (-1, True)
            )

        hovered = [-1]
        header_y = [0.0]
        span = [(0.0, 0.0)]
        real_headers_row = imgui.table_headers_row

        def headers_row_spy() -> None:
            real_headers_row()
            table = imgui.internal.get_current_table()
            hovered[0] = imgui.table_get_hovered_column()
            header_y[0] = table.inner_rect.min.y + 6.0
            span[0] = (table.inner_rect.min.x, table.inner_rect.max.x)

        monkeypatch.setattr(imgui, "table_headers_row", headers_row_spy)
        monkeypatch.setattr(TableRowPainter, "paint_plain", paint_plain)
        tables = TableStates(capacity=capacity)
        state = WidgetState(tables)
        flags = TableFlags.from_wire(["sortable", "resizable"])
        before = TableElement(
            id="t",
            columns=columns,
            rows=(("a", "b", "c", "s"),),
            column_widths=(1.0, 1.0, 1.0, 1.0) if widths is None else widths,
            flags=flags,
        )

        def show_before() -> None:
            frame(_renderer(before, state)._paint_widget)

        for _ in range(3):
            show_before()
        io = imgui.get_io()
        x = span[0][0]
        while hovered[0] != 3 and x < span[0][1]:
            x += 4.0
            io.add_mouse_pos_event(x, header_y[0])
            show_before()
        assert hovered[0] == 3
        # Step clear of the splitter's grab zone at the column's left edge.
        io.add_mouse_pos_event(x + 12.0, header_y[0])
        show_before()
        assert hovered[0] == 3
        io.add_mouse_button_event(0, True)
        show_before()
        io.add_mouse_button_event(0, False)
        show_before()
        assert seen[-1] == (3, True)
        if evict_between:
            for other in ("u1", "u2"):
                elem = TableElement(
                    id=other, columns=("A", "B"), rows=(("a", "b"),), flags=flags
                )
                for _ in range(3):
                    frame(_renderer(elem, state)._paint_widget)
        changed = TableElement(
            id="t",
            columns=after,
            rows=(tuple("abcd"[: len(after)]),),
            column_widths=(1.0, 2.0, 1.0, 1.0)[: len(after)]
            if widths is None
            else widths[: len(after)],
            flags=flags,
        )
        for _ in range(4):
            frame(_renderer(changed, state)._paint_widget)
        return seen[-1]

    def test_the_sort_moves_with_its_column(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        sort = self._sort_after_the_columns_change(
            frame, monkeypatch, ("A", "Status", "B", "C")
        )
        assert sort == (1, True)

    def test_a_renamed_column_keeps_its_sort_when_widths_change_too(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        sort = self._sort_after_the_columns_change(
            frame, monkeypatch, ("A", "B", "C", "Owner")
        )
        assert sort == (3, True)

    @pytest.mark.parametrize("widths", [(1.0, 1.0, 1.0, 1.0), ()])
    def test_a_reorder_keeps_the_sort_on_its_column_with_unchanged_widths(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
        widths: tuple[float, ...],
    ) -> None:
        sort = self._sort_after_the_columns_change(
            frame, monkeypatch, ("A", "Status", "B", "C"), widths=widths
        )
        assert sort == (1, True)

    @pytest.mark.parametrize("widths", [(1.0, 1.0, 1.0, 1.0), ()])
    def test_a_renamed_column_keeps_its_sort_with_unchanged_widths(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
        widths: tuple[float, ...],
    ) -> None:
        sort = self._sort_after_the_columns_change(
            frame, monkeypatch, ("A", "B", "C", "Owner"), widths=widths
        )
        assert sort == (3, True)

    def test_a_column_dropped_off_the_end_takes_its_sort_with_it(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        sort = self._sort_after_the_columns_change(
            frame, monkeypatch, ("A", "B", "C"), widths=(1.0, 1.0, 1.0)
        )
        assert sort == (0, True)

    def test_duplicate_labels_keep_their_own_sort(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        columns = ("X", "X", "Y", "X")
        sort = self._sort_after_the_columns_change(
            frame, monkeypatch, columns, columns=columns
        )
        assert sort == (3, True)

    def test_an_evicted_table_comes_back_unsorted_not_sorted_by_imguis_old_index(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        columns = ("P", "Q", "R", "S")
        sort = self._sort_after_the_columns_change(
            frame,
            monkeypatch,
            columns,
            widths=(1.0, 1.0, 1.0, 1.0),
            columns=columns,
            capacity=1,
            evict_between=True,
        )
        assert sort == (0, True)


class TestEvictedTablesStartFresh:
    """Past the cap a record and its ImGui table are forgotten together."""

    @pytest.mark.parametrize("is_dragged", [False, True])
    def test_an_evicted_table_applies_its_widths_when_shown_again(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
        is_dragged: bool,
    ) -> None:
        ratios: dict[str, float] = {}
        current = [""]
        dragging = [False]

        def paint_plain(self: TableRowPainter, pairs: object, num_cols: int) -> None:
            imgui.table_next_row()
            imgui.table_next_column()
            first = imgui.get_content_region_avail().x
            imgui.table_next_column()
            ratios[current[0]] = imgui.get_content_region_avail().x / first

        real_freeze = imgui.table_setup_scroll_freeze

        def freeze(cols: int, rows: int) -> None:
            # A drag lands after column setup, before the layout locks.
            if dragging[0]:
                imgui.internal.table_set_column_width(0, 100.0)
            real_freeze(cols, rows)

        monkeypatch.setattr(imgui, "table_setup_scroll_freeze", freeze)
        monkeypatch.setattr(TableRowPainter, "paint_plain", paint_plain)
        tables = TableStates(capacity=2)
        state = WidgetState(tables)

        def show(element_id: str, widths: tuple[float, ...], frames: int = 3) -> None:
            elem = TableElement(
                id=element_id,
                columns=("A", "B"),
                rows=(("x", "y"),),
                column_widths=widths,
                flags=TableFlags.from_wire(["resizable"]),
            )
            for _ in range(frames):
                current[0] = element_id
                frame(_renderer(elem, state)._paint_widget)

        show("t0", (1.0, 1.0))
        if is_dragged:
            dragging[0] = True
            show("t0", (1.0, 1.0), frames=1)
            dragging[0] = False
            show("t0", (1.0, 1.0), frames=2)
            assert ratios["t0"] != pytest.approx(1.0, rel=0.1)
        show("t1", (1.0, 1.0))
        show("t2", (1.0, 1.0))
        assert len(tables) == 2
        show("t0", (1.0, 3.0))
        assert ratios["t0"] == pytest.approx(3.0, rel=0.2)


class TestMoreTablesThanTheCapacity:
    def test_tables_drawn_every_frame_are_all_kept(
        self, frame: Callable[[Callable[[], None]], None]
    ) -> None:
        tables = TableStates(capacity=2)
        state = WidgetState(tables)
        elems = [
            TableElement(id=f"t{n}", columns=("A", "B"), rows=(("x", "y"),))
            for n in range(3)
        ]
        renderers = [_renderer(elem, state) for elem in elems]

        def all_three() -> None:
            for renderer in renderers:
                renderer._paint_widget()

        for _ in range(4):
            frame(all_three)
        assert len(tables) == 3


class TestTableSizing:
    """A table with no height of its own is as tall as its rows, and no wider."""

    @staticmethod
    def _paint_window(
        elem: TableElement,
        *,
        is_auto_resize: bool,
        frames: int,
    ) -> list[tuple[tuple[float, float], float, float]]:
        """Paint ``elem`` under some text; return per frame (window size, body gap).

        The body gap is how far the table's outer rect extends below its last row.
        """
        state = WidgetState(TableStates())
        renderer = _renderer(elem, state)
        gaps: list[float] = []
        scrolls: list[float] = []
        real_end_table = imgui.end_table

        def end_table_spy() -> None:
            table = imgui.internal.get_current_table()
            gaps.append(table.outer_rect.max.y - table.row_pos_y2)
            scrolls.append(table.inner_window.scroll_max.y)
            real_end_table()

        results: list[tuple[tuple[float, float], float, float]] = []
        flags = (
            int(imgui.WindowFlags_.always_auto_resize.value) if is_auto_resize else 0
        )
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(imgui, "end_table", end_table_spy)
            for _ in range(frames):
                imgui.new_frame()
                imgui.set_next_window_pos(imgui.ImVec2(0.0, 0.0))
                imgui.set_next_window_size(
                    imgui.ImVec2(900.0, 600.0), imgui.Cond_.first_use_ever.value
                )
                imgui.begin("sizing", True, flags)
                imgui.text("metrics")
                imgui.dummy(imgui.ImVec2(10.0, 220.0))
                renderer._paint_widget()
                size = imgui.get_window_size()
                imgui.end()
                imgui.render()
                results.append(((size.x, size.y), gaps[-1], scrolls[-1]))
        return results

    @staticmethod
    def _seven_rows() -> TableElement:
        return TableElement(
            id="t",
            columns=("ID", "Title", "Status"),
            rows=tuple((f"I{n}", "a title", "Open") for n in range(7)),
        )

    def test_there_is_no_empty_body_under_the_last_row(
        self, frame: Callable[[Callable[[], None]], None]
    ) -> None:
        # ``frame`` supplies the ImGui context; the test drives its own frames.
        results = self._paint_window(self._seven_rows(), is_auto_resize=False, frames=4)
        assert results[-1][1] < 3.0  # the table's own border, no empty strip

    def test_an_auto_resize_window_leaves_no_empty_strip_under_the_rows(
        self, frame: Callable[[Callable[[], None]], None]
    ) -> None:
        results = self._paint_window(self._seven_rows(), is_auto_resize=True, frames=6)
        assert results[-1][1] < 3.0

    def test_a_table_that_just_fits_shows_no_scrollbar(
        self, frame: Callable[[Callable[[], None]], None]
    ) -> None:
        results = self._paint_window(self._seven_rows(), is_auto_resize=False, frames=4)
        assert results[-1][2] == 0.0

    def test_an_auto_resize_window_holding_a_table_settles(
        self, frame: Callable[[Callable[[], None]], None]
    ) -> None:
        results = self._paint_window(self._seven_rows(), is_auto_resize=True, frames=10)
        sizes = [size for size, _, _ in results[3:]]
        assert len(set(sizes)) == 1

    def test_an_auto_resize_window_is_not_forced_past_its_content(
        self, frame: Callable[[Callable[[], None]], None]
    ) -> None:
        results = self._paint_window(self._seven_rows(), is_auto_resize=True, frames=10)
        width, height = results[-1][0]
        assert (width < 500.0, height < 500.0) == (True, True)

    @staticmethod
    def _suites() -> TableElement:
        return TableElement(
            id="suites",
            columns=("Suite", "Tests", "Failed", "Time (s)"),
            rows=(
                ("unit", "14876", "0", "720.4"),
                ("integration", "203", "0", "198.4"),
                ("e2e", "41", "2", "63.0"),
            ),
            style=TableStyle(column_align=("left", "right", "right", "right")),
        )

    def test_a_right_aligned_table_in_an_auto_resize_window_fits_its_columns(
        self, frame: Callable[[Callable[[], None]], None]
    ) -> None:
        results = self._paint_window(self._suites(), is_auto_resize=True, frames=10)
        width, _ = results[-1][0]
        assert 200.0 < width < 330.0

    def test_a_right_aligned_table_in_a_fixed_window_still_fills_it(
        self, frame: Callable[[Callable[[], None]], None]
    ) -> None:
        results = self._paint_window(self._suites(), is_auto_resize=False, frames=4)
        width, _ = results[-1][0]
        assert width == 900.0


class TestRealMouseInput:
    """Header clicks and splitter drags arrive as mouse events, not setter calls."""

    @staticmethod
    def _run(
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
        widths: tuple[float, ...],
        *,
        plan: Callable[
            [Callable[[tuple[float, ...]], None], imgui.internal.ImRect], None
        ],
    ) -> tuple[list[tuple[int, bool]], list[float]]:
        """Show a table under ``plan``'s control; return its sorts and width ratios."""
        sorts: list[tuple[int, bool]] = []
        ratios: list[float] = []
        rect: list[imgui.internal.ImRect] = []
        real_headers_row = imgui.table_headers_row

        def headers_row_spy() -> None:
            real_headers_row()
            rect[:] = [imgui.internal.get_current_table().inner_rect]

        def paint_plain(self: TableRowPainter, pairs: object, num_cols: int) -> None:
            imgui.table_next_row()
            imgui.table_next_column()
            first = imgui.get_content_region_avail().x
            imgui.table_next_column()
            ratios.append(imgui.get_content_region_avail().x / first)
            specs = cast("imgui.TableSortSpecs | None", imgui.table_get_sort_specs())
            sorts.append(
                (
                    specs.get_specs(0).column_index,
                    int(specs.get_specs(0).sort_direction)
                    == int(imgui.SortDirection.ascending),
                )
                if specs is not None and specs.specs_count
                else (-1, True)
            )

        monkeypatch.setattr(imgui, "table_headers_row", headers_row_spy)
        monkeypatch.setattr(TableRowPainter, "paint_plain", paint_plain)
        tables = TableStates()
        state = WidgetState(tables)

        def show(shown: tuple[float, ...]) -> None:
            elem = TableElement(
                id="t",
                columns=("A", "B"),
                rows=(("x", "y"),),
                column_widths=shown,
                flags=TableFlags.from_wire(["sortable", "resizable"]),
            )
            frame(_renderer(elem, state)._paint_widget)

        show(widths)
        show(widths)
        plan(show, rect[0])
        return sorts, ratios

    @staticmethod
    def _press_at(
        show: Callable[[tuple[float, ...]], None],
        widths: tuple[float, ...],
        x: float,
        y: float,
    ) -> None:
        """Move to ``(x, y)``, press and release the left button over frames."""
        io = imgui.get_io()
        io.add_mouse_pos_event(x, y)
        show(widths)
        io.add_mouse_button_event(0, True)
        show(widths)
        io.add_mouse_button_event(0, False)
        show(widths)

    def test_a_real_header_click_sorts_and_survives_a_width_change(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def plan(
            show: Callable[[tuple[float, ...]], None], rect: imgui.internal.ImRect
        ) -> None:
            half = (rect.max.x - rect.min.x) / 2.0
            self._press_at(show, (1.0, 1.0), rect.min.x + half * 1.5, rect.min.y + 6.0)
            for _ in range(3):
                show((1.0, 3.0))

        sorts, _ = self._run(frame, monkeypatch, (1.0, 1.0), plan=plan)
        assert (sorts[5], sorts[-1]) == ((1, True), (1, True))

    def test_a_real_splitter_drag_resizes_and_survives_an_unchanged_re_show(
        self,
        frame: Callable[[Callable[[], None]], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def plan(
            show: Callable[[tuple[float, ...]], None], rect: imgui.internal.ImRect
        ) -> None:
            border = rect.min.x + (rect.max.x - rect.min.x) / 2.0
            io = imgui.get_io()
            io.add_mouse_pos_event(border, rect.min.y + 6.0)
            show((1.0, 1.0))
            io.add_mouse_button_event(0, True)
            show((1.0, 1.0))
            io.add_mouse_pos_event(border + 120.0, rect.min.y + 6.0)
            show((1.0, 1.0))
            io.add_mouse_button_event(0, False)
            show((1.0, 1.0))
            for _ in range(3):
                show((1.0, 1.0))

        _, ratios = self._run(frame, monkeypatch, (1.0, 1.0), plan=plan)
        assert ratios[-1] < 0.6


class TestTableInAContentFitFrame:
    """A frame that opens at its content size holds a table's every row."""

    def test_a_small_table_in_a_columns_group_does_not_scroll(
        self, frame: Callable[[Callable[[], None]], None]
    ) -> None:
        scene = {
            "kind": "group",
            "id": "cols",
            "layout": "columns",
            "children": [
                {"kind": "text", "id": "s", "content": "Build status: green\nLast run"},
                {
                    "kind": "table",
                    "id": "t",
                    "columns": ["Name", "Qty"],
                    "rows": [["alpha", "3"], ["beta", "10"]],
                },
            ],
        }
        factory = ImGuiRendererFactory(
            widget_state=WidgetState(TableStates()),
            popups=PopupLedger(),
            texture_cache=TextureCache(),
            emit=lambda _message: None,
            markdown_links=MarkdownLinks.detached(),
        )
        element = agent_element_factory().element_from_dict(scene)
        element.bind_renderer_factory(factory)
        scrolls: list[float] = []
        real_end_table = imgui.end_table

        def end_table_spy() -> None:
            table = imgui.internal.get_current_table()
            scrolls.append(table.inner_window.scroll_max.y)
            real_end_table()

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(imgui, "end_table", end_table_spy)
            for _ in range(6):
                imgui.new_frame()
                imgui.set_next_window_pos(imgui.ImVec2(30.0, 40.0))
                imgui.set_next_window_size(
                    imgui.ImVec2(0.0, 0.0), imgui.Cond_.first_use_ever.value
                )
                imgui.set_next_window_size_constraints(
                    imgui.ImVec2(160.0, 80.0), imgui.ImVec2(1200.0, 800.0)
                )
                imgui.begin("content fit", True, 0)
                element.render()
                imgui.end()
                imgui.render()
        assert max(scrolls) == 0.0
