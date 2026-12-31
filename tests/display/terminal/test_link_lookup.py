"""A link is looked up once, until the pointed cell or the screen changes."""

from __future__ import annotations

from collections.abc import Iterator
from unittest.mock import Mock

import pytest
from imgui_bundle import imgui

from punt_lux.display.terminal.screen_link import ScreenLink
from punt_lux.display.terminal.view import TerminalView
from punt_lux.terminal.ffi_screen_cells import ScreenCells
from tests.display.terminal.imgui_screen import Screen, numbered, shown

_URL = "https://example.com/pr/915"
_LINE = f"\r\nopen {_URL} now"  # under "alpha bravo charlie", on row 1
_ON = 12  # a column inside the address


@pytest.fixture
def screen(monkeypatch: pytest.MonkeyPatch) -> Iterator[Screen]:
    with shown(monkeypatch) as opened:
        opened.view.feed(_LINE.encode())
        opened.frame()
        opened.key(imgui.Key.mod_ctrl, down=True)
        yield opened


@pytest.fixture
def lookups(monkeypatch: pytest.MonkeyPatch) -> Mock:
    found = Mock(side_effect=ScreenLink.at)
    monkeypatch.setattr(ScreenLink, "at", found)
    return found


def _underlined(screen: Screen) -> tuple[tuple[int, int, int], ...]:
    return screen.view.links.underlined(screen.view.term)


def test_a_still_pointer_on_a_still_screen_is_looked_up_once(
    screen: Screen, lookups: Mock
) -> None:
    screen.point(_ON, 1)
    screen.frame(20)
    assert lookups.call_count == 1


def test_another_cell_is_looked_up(screen: Screen, lookups: Mock) -> None:
    screen.point(_ON, 1)
    screen.point(_ON + 1, 1)
    assert lookups.call_count == 2


def test_output_is_looked_up_again(screen: Screen) -> None:
    screen.point(_ON, 1)
    screen.view.feed(b"\x1b[2;1H\x1b[2Kopen nothing")
    screen.frame()
    assert _underlined(screen) == ()


def test_scrolling_is_looked_up_again(screen: Screen) -> None:
    screen.view.feed(numbered(0, 40))
    screen.view.screen.scroll_by(-500)
    screen.frame()
    screen.point(_ON, 1)
    assert _underlined(screen) != ()
    screen.view.screen.scroll_by(500)
    screen.frame()
    assert _underlined(screen) == ()


def test_a_resize_is_looked_up_again(screen: Screen, lookups: Mock) -> None:
    screen.point(_ON, 1)
    screen.view.resize_from_daemon(20, screen.view.rows)
    screen.frame(1)
    assert lookups.call_count == 2


def test_a_replaced_snapshot_is_looked_up_again(screen: Screen) -> None:
    screen.point(_ON, 1)
    other = TerminalView(screen.view.cols, screen.view.rows)
    other.feed(b"\r\nfresh screen, no links here")
    screen.view.adopt(other.term)
    screen.frame()
    assert _underlined(screen) == ()


@pytest.mark.parametrize(
    "line", ["-" * 200, "QUJD" * 1000, "see https://a.dev/1 then " + "=" * 80]
)
def test_a_run_no_scheme_reaches_is_not_read_cell_by_cell(
    monkeypatch: pytest.MonkeyPatch, line: str
) -> None:
    view = TerminalView(200, 40)
    view.feed(line.encode())
    reads = Mock()
    real = ScreenCells.read

    def read(cells: ScreenCells, col: int, row: int) -> object:
        reads()
        return real(cells, col, row)

    monkeypatch.setattr(ScreenCells, "read", read)
    at = len(line) - 40
    assert ScreenLink.at(view.term, (at % 200, at // 200)) is None
    assert reads.call_count <= 8  # the cell and what a scheme could still need
    view.close()


@pytest.mark.parametrize("col", range(8))
def test_an_address_is_found_from_any_cell_of_its_scheme(col: int) -> None:
    view = TerminalView(40, 6)
    view.feed(b"https://x.dev/a")
    assert ScreenLink.at(view.term, (col, 0)) is not None
    view.close()


def test_an_address_far_past_its_scheme_is_found() -> None:
    view = TerminalView(200, 40)
    url = "https://x.dev/?q=" + "a" * 1900
    view.feed(f"see {url}".encode())
    link = ScreenLink.at(view.term, (100, 9))
    assert link is not None
    assert link.url == url
    view.close()
