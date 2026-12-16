"""TableHeight — a short table is sized to its rows, a long one keeps its request."""

from __future__ import annotations

import pytest

from punt_lux.display.renderers.imgui.table_height import TableHeight

_HEIGHT = TableHeight(
    available=400.0, header_height=20.0, row_height=20.0, line_height=14.0, slack=4.0
)


def _rows(count: int, cell: str = "x") -> tuple[tuple[object, ...], ...]:
    return tuple((cell, index) for index in range(count))


def test_few_rows_shrink_the_table_to_header_plus_rows() -> None:
    assert _HEIGHT.outer(0.0, _rows(3)) == 4 * 20.0 + 4.0


def test_many_rows_keep_the_full_height_request() -> None:
    assert _HEIGHT.outer(0.0, _rows(100)) == 0.0


def test_a_reserve_request_is_kept_when_the_rows_need_it() -> None:
    assert _HEIGHT.outer(-100.0, _rows(100)) == -100.0


def test_a_short_table_ignores_a_reserve_it_does_not_need() -> None:
    assert _HEIGHT.outer(-100.0, _rows(2)) == 3 * 20.0 + 4.0


def test_rows_that_exactly_fill_the_space_keep_the_request() -> None:
    exact = TableHeight(
        available=404.0,
        header_height=20.0,
        row_height=20.0,
        line_height=14.0,
        slack=4.0,
    )
    assert exact.outer(0.0, _rows(19)) == 0.0  # (19 + 1) * 20 + 4 == 404


def test_rows_one_line_short_of_the_space_shrink_to_fit() -> None:
    exact = TableHeight(
        available=404.0,
        header_height=20.0,
        row_height=20.0,
        line_height=14.0,
        slack=4.0,
    )
    assert exact.outer(0.0, _rows(18)) == 19 * 20.0 + 4.0


@pytest.mark.parametrize("available", [0.0, -4.0])
def test_no_room_sizes_the_table_to_its_rows(available: float) -> None:
    """A window still fitting its content offers no height; the rows set it."""
    cramped = TableHeight(
        available=available,
        header_height=20.0,
        row_height=20.0,
        line_height=14.0,
        slack=4.0,
    )
    assert cramped.outer(0.0, _rows(2)) == 3 * 20.0 + 4.0


@pytest.mark.parametrize("count", [0, 1])
def test_an_empty_table_is_just_its_header(count: int) -> None:
    assert _HEIGHT.outer(0.0, _rows(count)) == (count + 1) * 20.0 + 4.0


def test_a_multi_line_cell_adds_its_extra_lines_to_its_row() -> None:
    rows: tuple[tuple[object, ...], ...] = (("a", 1), ("b\nc\nd", 2), ("e", 3))
    assert _HEIGHT.outer(0.0, rows) == 4 * 20.0 + 4.0 + 2 * 14.0


def test_a_row_counts_only_its_tallest_cell() -> None:
    rows: tuple[tuple[object, ...], ...] = (("a\nb", "c\nd\ne"),)
    assert _HEIGHT.outer(0.0, rows) == 2 * 20.0 + 4.0 + 2 * 14.0


def test_multi_line_rows_that_overflow_keep_the_request() -> None:
    rows = tuple(("a\nb\nc\nd\ne\nf", index) for index in range(17))
    assert _HEIGHT.outer(0.0, rows) == 0.0


def test_a_tall_header_is_budgeted_separately_from_the_rows() -> None:
    tall = TableHeight(
        available=400.0,
        header_height=48.0,
        row_height=20.0,
        line_height=14.0,
        slack=4.0,
    )
    assert tall.outer(0.0, _rows(3)) == 48.0 + 3 * 20.0 + 4.0


def test_a_tall_header_can_make_a_table_that_would_fit_keep_the_request() -> None:
    tall = TableHeight(
        available=404.0,
        header_height=48.0,
        row_height=20.0,
        line_height=14.0,
        slack=4.0,
    )
    assert tall.outer(0.0, _rows(18)) == 0.0  # 48 + 18 * 20 + 4 == 412 > 404
