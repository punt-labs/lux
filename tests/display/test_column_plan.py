"""ColumnPlan splits a columns group's children into table rows."""

from __future__ import annotations

from punt_lux.display.renderers.imgui.column_plan import ColumnPlan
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
