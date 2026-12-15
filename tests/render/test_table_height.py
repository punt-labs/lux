"""TableHeight — a short table is sized to its rows, a long one keeps its request."""

from __future__ import annotations

import pytest

from punt_lux.display.renderers.imgui.table_height import TableHeight

_HEIGHT = TableHeight(available=400.0, row_height=20.0, slack=4.0)


def test_few_rows_shrink_the_table_to_header_plus_rows() -> None:
    assert _HEIGHT.outer(0.0, 3) == 4 * 20.0 + 4.0


def test_many_rows_keep_the_full_height_request() -> None:
    assert _HEIGHT.outer(0.0, 100) == 0.0


def test_a_reserve_request_is_kept_when_the_rows_need_it() -> None:
    assert _HEIGHT.outer(-100.0, 100) == -100.0


def test_a_short_table_ignores_a_reserve_it_does_not_need() -> None:
    assert _HEIGHT.outer(-100.0, 2) == 3 * 20.0 + 4.0


def test_rows_that_exactly_fill_the_space_keep_the_request() -> None:
    rows = 19  # (19 + 1) * 20 + 4 = 404, more than the 400 available
    assert _HEIGHT.outer(0.0, rows) == 0.0


def test_no_room_leaves_the_request_unchanged() -> None:
    cramped = TableHeight(available=0.0, row_height=20.0, slack=4.0)
    assert cramped.outer(-60.0, 1) == -60.0


@pytest.mark.parametrize("rows", [0, 1])
def test_an_empty_table_is_just_its_header(rows: int) -> None:
    assert _HEIGHT.outer(0.0, rows) == (rows + 1) * 20.0 + 4.0
