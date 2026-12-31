"""What the cells of a real terminal's screen are read as."""

from __future__ import annotations

import pytest

pytest.importorskip("pyghostty", reason="cell reads need the display extra")

from pyghostty import GhosttyError

from punt_lux.terminal.ffi import Terminal
from punt_lux.terminal.ffi_screen_cells import ScreenCell, ScreenCells

_COLS, _ROWS = 10, 3


def _screen(data: str) -> ScreenCells:
    term = Terminal(cols=_COLS, rows=_ROWS)
    term.feed(data.encode())
    return ScreenCells(term)


def test_a_narrow_cell_holds_its_character() -> None:
    assert _screen("ab").read(1, 0) == ScreenCell("narrow", "b", "")


def test_an_unwritten_cell_reads_as_a_space() -> None:
    assert _screen("ab").read(5, 1) == ScreenCell("narrow", " ", "")


def test_a_combining_mark_stays_in_its_cell() -> None:
    assert _screen("e\u0301").read(0, 0).text == "e\u0301"


def test_a_wide_character_is_followed_by_its_tail() -> None:
    cells = _screen("漢")
    assert [cells.read(col, 0).width for col in (0, 1)] == ["wide", "tail"]


def test_a_wide_character_that_wraps_leaves_a_head() -> None:
    cells = _screen("a" * (_COLS - 1) + "漢")
    assert (cells.read(_COLS - 1, 0).width, cells.read(0, 1).text) == ("head", "漢")


def test_a_soft_wrapped_row_runs_into_the_next() -> None:
    cells = _screen("a" * (_COLS + 1))
    assert (cells.wraps(0), cells.continues(1)) == (True, True)


def test_a_line_break_joins_no_rows() -> None:
    cells = _screen("a\r\nb")
    assert (cells.wraps(0), cells.continues(1)) == (False, False)


def test_text_across_a_wrap_is_one_line() -> None:
    cells = _screen("abcdefghijklm")
    assert cells.text((8, 0), (1, 1)) == "ijkl"


def test_a_cell_carries_its_osc_8_target() -> None:
    cells = _screen("\x1b]8;;https://x.dev\x1b\\ab\x1b]8;;\x1b\\c")
    assert [cells.read(col, 0).target for col in (1, 2)] == ["https://x.dev", ""]


def test_the_screen_counts_its_scrollback() -> None:
    cells = _screen("line\r\n" * 5)
    assert (cells.cols, cells.rows) == (_COLS, 6)


@pytest.mark.parametrize("cell", [(_COLS, 0), (0, _ROWS)], ids=["col", "row"])
def test_a_cell_outside_the_screen_cannot_be_read(cell: tuple[int, int]) -> None:
    with pytest.raises(GhosttyError):
        _screen("ab").read(*cell)
