"""Pointing at a path does work that grows no faster than the text.

Work is counted as cells read and lines run, so no clock is involved.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from types import FrameType
from typing import Self
from unittest.mock import patch

import pytest

from punt_lux.display.terminal import path_lead
from punt_lux.display.terminal.screen_path import ScreenPath
from punt_lux.display.terminal.view import TerminalView
from punt_lux.terminal.ffi_screen_cells import ScreenCell, ScreenCells


@pytest.fixture
def view() -> Iterator[TerminalView]:
    terminal = TerminalView(100, 30)
    yield terminal
    terminal.close()


class _LinesRun:
    """Count the lines run in one module."""

    count: int
    _filename: str

    def __new__(cls, filename: str) -> Self:
        self = super().__new__(cls)
        self.count = 0
        self._filename = filename
        return self

    def __call__(self, frame: FrameType, event: str, _arg: object) -> Self | None:
        if frame.f_code.co_filename != self._filename:
            return None
        self.count += event == "line"
        return self


def test_a_long_path_is_read_without_walking_its_cells(view: TerminalView) -> None:
    view.feed(b"abc/" * 250 + b"a.py")
    reads: list[tuple[int, int]] = []
    real = ScreenCells.read

    def counted(cells: ScreenCells, col: int, row: int) -> ScreenCell:
        reads.append((col, row))
        return real(cells, col, row)

    with patch.object(ScreenCells, "read", counted):
        found = ScreenPath.at(view.term, (50, 2))
    assert found is not None
    assert (len(found.text), len(reads)) == (1004, 1)


@pytest.mark.parametrize("opener", ["(", "[", "*", "a("])
def test_the_part_before_a_path_costs_no_more_than_its_length(opener: str) -> None:
    run = opener * 2000
    lines = _LinesRun(path_lead.__file__)
    before = sys.gettrace()
    sys.settrace(lines)
    try:
        _ = path_lead.PathLead(run).length
    finally:
        sys.settrace(before)
    assert lines.count < 10 * len(run)


def test_a_path_behind_a_link_on_its_row_is_still_found(view: TerminalView) -> None:
    view.feed(b"\x1b]8;;https://x.dev\x1b\\PR\x1b]8;;\x1b\\ src/app.py:3")
    found = ScreenPath.at(view.term, (5, 0))
    assert found is not None
    assert (found.text, found.spans) == ("src/app.py:3", ((0, 3, 14),))


def test_a_path_after_cells_never_written_is_underlined_where_it_is(
    view: TerminalView,
) -> None:
    view.feed(b"a\x1b[9Gsrc/app.py")
    found = ScreenPath.at(view.term, (10, 0))
    assert found is not None
    assert found.spans == ((0, 8, 17),)
