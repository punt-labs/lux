"""A selection gesture reads only cells the screen holds."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from punt_lux.display.terminal.selection import Selection
from punt_lux.display.terminal.view import TerminalView
from tests.display.terminal.imgui_screen import Screen, numbered, screen

__all__ = ["screen"]

_SHRINK = b"\x1b[?40h\x1b[?3l"  # the program takes the screen to 80 columns
_PAST = 90  # a column the shrunk screen no longer has


def _shrink(screen: Screen) -> None:
    screen.view.feed(_SHRINK)
    screen.frame()


@pytest.mark.parametrize("clicks", [2, 3], ids=["word", "line"])
def test_past_the_edge_there_is_no_word_or_line(screen: Screen, clicks: int) -> None:
    _shrink(screen)
    screen.clicks(clicks, _PAST)
    assert screen.clipboard == []


def test_a_drag_past_a_shrunk_screen_reaches_its_last_cell(screen: Screen) -> None:
    screen.point(75)
    screen.button(down=True)
    screen.point(_PAST)
    _shrink(screen)  # which also clears it
    screen.view.feed(b"\x1b[1;76Htail")
    screen.frame()
    screen.point(_PAST + 1)
    screen.button(down=False)
    assert screen.clipboard == ["tail"]


def test_a_drag_begun_past_the_edge_starts_at_the_last_cell(screen: Screen) -> None:
    _shrink(screen)
    screen.view.feed(b"\x1b[1;76Htail")
    screen.frame()
    screen.drag(_PAST, 75)
    assert screen.clipboard == ["tail"]


@pytest.fixture
def view() -> Iterator[TerminalView]:
    terminal = TerminalView(40, 6)
    terminal.feed(b"first" + numbered(0, 30))
    yield terminal
    terminal.close()


@pytest.mark.parametrize(
    ("anchor", "moved"),
    [((0, 25), (3, 5)), ((0, 0), (3, 30)), ((60, 2), (3, 2))],
    ids=["anchor-row", "moving-row", "anchor-col"],
)
def test_a_drag_over_cleared_scrollback_stays_on_the_screen(
    view: TerminalView, anchor: tuple[int, int], moved: tuple[int, int]
) -> None:
    selection = Selection(view.term)
    selection.start_drag(anchor)
    view.feed(b"\x1b[3J")  # only the six rows on screen are left
    selection.extend_drag(moved, has_moved=True)
    assert selection.text()


@pytest.mark.parametrize("cell", [(40, 0), (0, 6)], ids=["col", "row"])
def test_there_is_no_word_past_the_screen(
    view: TerminalView, cell: tuple[int, int]
) -> None:
    selection = Selection(view.term)
    assert (selection.select_word(cell), selection.select_line(cell)) == (False, False)
