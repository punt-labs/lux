"""TableSortCarry against real ImGui: restore after a reset, but a click wins."""

from __future__ import annotations

from typing import TYPE_CHECKING

from imgui_bundle import imgui

from punt_lux.display.renderers.imgui.table_cell_painter import CellPainter
from punt_lux.display.renderers.imgui.table_heading import TableHeading
from punt_lux.display.renderers.imgui.table_sort_carry import TableSortCarry
from punt_lux.display.replica.saved_sort import SortSpecs
from punt_lux.display.replica.table_state import TableState
from punt_lux.wire.model.elements.table_style import TableStyle

if TYPE_CHECKING:
    from collections.abc import Callable

    import pytest

    Frame = Callable[[Callable[[], None]], None]

_SORTABLE = int(imgui.TableFlags_.sortable.value)
_NINE = tuple(f"c{index}" for index in range(9))


def _record(
    sort: SortSpecs | None = None, *, is_reset_pending: bool = False
) -> TableState:
    """Build a table record holding ``sort`` and, optionally, an armed reset."""
    table = TableState()
    if sort is not None:
        table.save_sort(sort, _NINE)
    if is_reset_pending:
        table.arm_reset()
    return table


def _sort(column: int, *, ascending: bool) -> None:
    direction = (
        imgui.SortDirection.ascending if ascending else imgui.SortDirection.descending
    )
    imgui.internal.table_set_column_sort_direction(column, direction, False)


def _draw(
    frame: Frame,
    monkeypatch: pytest.MonkeyPatch,
    carry: TableSortCarry,
    *,
    reset_has_run: bool,
    columns: int = 2,
    click: tuple[int, bool] | None = None,
) -> SortSpecs:
    """Draw one header row (a ``click`` lands inside it); return the live sort."""
    real = TableHeading.draw
    live: list[SortSpecs] = []

    def clicking(heading: TableHeading) -> None:
        real(heading)
        if click is not None:
            _sort(click[0], ascending=click[1])

    def body() -> None:
        if imgui.begin_table("t", columns, _SORTABLE):
            for index in range(columns):
                imgui.table_setup_column(f"c{index}")
            names = tuple(f"c{index}" for index in range(columns))
            carry.header_row(
                TableHeading(names, CellPainter(TableStyle(), sortable=True)),
                reset_has_run=reset_has_run,
            )
            live.append(TableSortCarry.live())
            imgui.end_table()

    monkeypatch.setattr(TableHeading, "draw", clicking)
    frame(body)
    return live[-1]


class TestHeaderRow:
    def test_a_saved_sort_is_restored_once_a_reset_has_run(
        self, frame: Frame, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        table = _record(((1, False),))
        live = _draw(frame, monkeypatch, TableSortCarry(table), reset_has_run=True)
        assert live == ((1, False),)

    def test_a_click_beats_the_restore(
        self, frame: Frame, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        table = _record(((1, False),))
        live = _draw(
            frame,
            monkeypatch,
            TableSortCarry(table),
            reset_has_run=True,
            click=(1, True),
        )
        assert (live, table.sort_within(_NINE)) == (((1, True),), ((1, True),))

    def test_a_click_on_the_frame_that_arms_a_reset_is_carried(
        self, frame: Frame, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        table = _record(((0, True),), is_reset_pending=True)
        _draw(
            frame,
            monkeypatch,
            TableSortCarry(table),
            reset_has_run=False,
            click=(1, False),
        )
        assert table.sort_within(_NINE) == ((1, False),)

    def test_no_click_and_no_reset_leaves_the_saved_sort(
        self, frame: Frame, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        table = _record(((0, True),))
        _draw(frame, monkeypatch, TableSortCarry(table), reset_has_run=False)
        assert table.sort_within(_NINE) == ((0, True),)

    def test_a_saved_column_the_table_no_longer_has_is_dropped_on_restore(
        self, frame: Frame, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        table = _record(((3, False), (1, True)))
        live = _draw(frame, monkeypatch, TableSortCarry(table), reset_has_run=True)
        assert live == ((1, True),)


class TestRecordLive:
    def test_it_saves_and_returns_the_live_sort(
        self, frame: Frame, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        table = _record()
        carry = TableSortCarry(table)
        _draw(frame, monkeypatch, carry, reset_has_run=False, click=(1, False))
        saved: list[SortSpecs] = []

        def body() -> None:
            if imgui.begin_table("t", 2, _SORTABLE):
                imgui.table_setup_column("c0")
                imgui.table_setup_column("c1")
                saved.append(carry.record_live(_NINE))
                imgui.end_table()

        frame(body)
        assert table.sort_within(_NINE) == saved[-1] == ((1, False),)

    def test_it_saves_on_the_frame_that_arms_a_reset(self, frame: Frame) -> None:
        table = _record(((0, True),), is_reset_pending=True)
        carry = TableSortCarry(table)

        def body() -> None:
            if imgui.begin_table("t", 2, _SORTABLE):
                imgui.table_setup_column("c0")
                imgui.table_setup_column("c1")
                imgui.table_headers_row()
                _sort(1, ascending=False)
                carry.record_live(_NINE)
                imgui.end_table()

        frame(body)
        assert table.sort_within(_NINE) == ((1, False),)


class TestRestoreWithNothingToRestore:
    def test_a_sort_saved_as_empty_leaves_the_resets_default(
        self, frame: Frame, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        live = _draw(
            frame, monkeypatch, TableSortCarry(_record(())), reset_has_run=True
        )
        assert live == ((0, True),)

    def test_a_sort_that_was_never_recorded_leaves_the_resets_default(
        self, frame: Frame, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        live = _draw(frame, monkeypatch, TableSortCarry(_record()), reset_has_run=True)
        assert live == ((0, True),)
