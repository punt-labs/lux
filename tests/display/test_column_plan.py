"""ColumnPlan splits a columns group's children into table rows."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from punt_lux.display import live_context
from punt_lux.display.renderers.imgui import column_plan
from punt_lux.display.renderers.imgui.column_plan import ColumnCursor, ColumnPlan
from punt_lux.display.renderers.imgui.column_sizing import ColumnSizing

_FIT = ColumnSizing.FIT
_STRETCH = ColumnSizing.STRETCH


def test_children_over_the_limit_split_into_full_rows_then_a_short_one() -> None:
    plan = ColumnPlan.of([_STRETCH] * 70, 32)
    assert [len(row) for row in plan.rows] == [32, 32, 6]


def test_no_children_is_an_empty_plan() -> None:
    assert ColumnPlan.of([], 32).is_empty


def test_a_child_names_its_row_and_whether_it_starts_one() -> None:
    plan = ColumnPlan.of([_STRETCH] * 40, 32)
    assert [(plan.row_of(i), plan.starts_row(i)) for i in (0, 31, 32, 39)] == [
        (0, True),
        (0, False),
        (1, True),
        (1, False),
    ]


def test_a_child_keeps_its_own_sizing_across_rows() -> None:
    sizings = [_STRETCH] * 32 + [_FIT, _STRETCH]
    plan = ColumnPlan.of(sizings, 32)
    assert [plan.sizing_at(i) for i in (0, 32, 33)] == [_STRETCH, _FIT, _STRETCH]


@pytest.mark.parametrize("failing_row", [1, 2])
def test_a_table_whose_column_setup_raises_is_still_closed(
    monkeypatch: pytest.MonkeyPatch, failing_row: int
) -> None:
    fake = MagicMock()
    open_tables = 0
    begun = 0

    def begin_table(*_: object) -> bool:
        nonlocal open_tables, begun
        begun += 1
        open_tables += 1
        return True

    def end_table() -> None:
        nonlocal open_tables
        open_tables -= 1

    def setup_column(*_: object) -> None:
        if begun == failing_row:
            msg = "column setup failed"
            raise RuntimeError(msg)

    window = fake.get_current_context.return_value.current_window
    window.auto_fit_frames_x = 0
    window.flags = 0
    fake.begin_table.side_effect = begin_table
    fake.end_table.side_effect = end_table
    fake.table_setup_column.side_effect = setup_column
    monkeypatch.setattr(column_plan, "imgui", fake)
    monkeypatch.setattr(live_context, "imgui", fake)
    cursor = ColumnCursor(ColumnPlan.of([_STRETCH] * 40, 32), "t")

    with pytest.raises(RuntimeError, match="column setup failed"):
        cursor.open()
        for _ in range(40):
            cursor.next_cell()
    cursor.close()

    assert open_tables == 0
