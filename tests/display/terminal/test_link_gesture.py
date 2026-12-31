"""Ctrl (Cmd on macOS) underlines the web link under the pointer; a click opens it."""

from __future__ import annotations

import webbrowser
from collections.abc import Callable, Iterator
from unittest.mock import Mock

import pytest
from imgui_bundle import imgui

from punt_lux.display.browser_opener import BrowserOpener
from punt_lux.display.render_loop import RenderLoop
from punt_lux.display.terminal.link_gesture import LinkGesture
from punt_lux.display.terminal.painter import Painter
from punt_lux.display.terminal.remote_sessions import RemoteSessions
from punt_lux.display.terminal.screen_link import ScreenLinks
from tests.display.terminal.imgui_screen import Screen, numbered, shown

_URL = "https://example.com/pr/915"
_LINE = f"\r\nopen {_URL} now"  # under "alpha bravo charlie", on row 1
_ON = 12  # a column inside the address
_OFF = 2  # a column of "open"
_MOUSE_PROGRAM = b"\x1b[?1002h\x1b[?1006h"


def _ignore(_severity: str, _message: str, _context: str) -> None:
    """Drop a browser failure."""


def _inline(work: Callable[[], None]) -> None:
    work()


class _Desktop:
    """A terminal on screen with a fake browser; never the user's own."""

    def __init__(self, screen: Screen, opened: list[str]) -> None:
        self.screen, self.opened = screen, opened
        self.sent: list[bytes] = []
        screen.view.on_input = self.sent.append

    def hold(self, key: imgui.Key = imgui.Key.mod_ctrl, *, down: bool = True) -> None:
        self.screen.key(key, down=down)

    def click(self, col: int, row: int = 1) -> None:
        self.screen.point(col, row)
        self.screen.button(down=True)
        self.screen.button(down=False)

    @property
    def underlined(self) -> tuple[tuple[int, int, int], ...]:
        return self.screen.view.links.underlined(self.screen.view.term)


@pytest.fixture
def desktop(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Desktop]:
    opened: list[str] = []

    def browser(url: str) -> bool:
        opened.append(url)
        return True

    opener = BrowserOpener(browser, _ignore, _inline)
    monkeypatch.setattr(LinkGesture, "_browser", opener)
    with shown(monkeypatch) as screen:
        screen.view.feed(_LINE.encode())
        screen.frame()
        yield _Desktop(screen, opened)


_SPAN = (1, 5, 4 + len(_URL))


def test_the_modifier_underlines_the_link_under_the_pointer(desktop: _Desktop) -> None:
    desktop.hold()
    desktop.screen.point(_ON, 1)
    assert desktop.underlined == (_SPAN,)


def test_nothing_is_underlined_without_the_modifier(desktop: _Desktop) -> None:
    desktop.screen.point(_ON, 1)
    assert desktop.underlined == ()


def test_letting_go_of_the_modifier_takes_the_underline(desktop: _Desktop) -> None:
    desktop.hold()
    desktop.screen.point(_ON, 1)
    desktop.hold(down=False)
    assert desktop.underlined == ()


def test_nothing_is_underlined_off_the_link(desktop: _Desktop) -> None:
    desktop.hold()
    desktop.screen.point(_OFF, 1)
    assert desktop.underlined == ()


def test_under_the_last_row_is_off_the_link(desktop: _Desktop) -> None:
    rows = desktop.screen.view.rows
    desktop.screen.view.feed(b"\r\n" * (rows - 2) + _URL.encode())
    desktop.hold()
    desktop.screen.point_below(3, 2.0)
    assert desktop.underlined == ()


def test_the_underline_is_drawn_under_the_link(
    desktop: _Desktop, monkeypatch: pytest.MonkeyPatch
) -> None:
    desktop.hold()
    desktop.screen.point(_ON, 1)
    draw = Mock()
    monkeypatch.setattr(imgui, "get_window_draw_list", lambda: draw)
    grid, view = desktop.screen.grid, desktop.screen.view
    Painter.underline_cells(grid, view.state.rows, view.links.underlined(view.term))
    ends = [call.args[:2] for call in draw.add_line.call_args_list]
    y = grid.top_left(0, 2).y - 1
    assert (ends[0][0].x, ends[-1][1].x) == (
        grid.top_left(5, 1).x,
        grid.top_left(5 + len(_URL), 1).x,
    )
    assert {point.y for pair in ends for point in pair} == {y}


def test_a_click_opens_the_link_once(desktop: _Desktop) -> None:
    desktop.hold()
    desktop.click(_ON)
    desktop.screen.frame()
    assert desktop.opened == [_URL]


def test_a_press_alone_opens_nothing(desktop: _Desktop) -> None:
    desktop.hold()
    desktop.screen.point(_ON, 1)
    desktop.screen.button(down=True)
    assert desktop.opened == []


def test_dragging_off_the_link_opens_nothing(desktop: _Desktop) -> None:
    desktop.hold()
    desktop.screen.point(_ON, 1)
    desktop.screen.button(down=True)
    desktop.screen.point(_OFF, 1)
    desktop.screen.button(down=False)
    assert desktop.opened == []
    assert desktop.screen.view.screen.selected == ""


@pytest.mark.parametrize("col", [_ON, _ON + 1, 4 + len(_URL)])
def test_a_link_scrolled_away_opens_from_any_cell_it_covered(
    desktop: _Desktop, col: int
) -> None:
    desktop.hold()
    desktop.screen.point(_ON, 1)
    desktop.screen.button(down=True)
    desktop.screen.view.feed(numbered(0, 40))
    desktop.screen.point(col, 1)
    desktop.screen.button(down=False)
    assert desktop.opened == [_URL]


def test_a_link_scrolled_away_does_not_open_from_beside_it(
    desktop: _Desktop,
) -> None:
    desktop.hold()
    desktop.screen.point(_ON, 1)
    desktop.screen.button(down=True)
    desktop.screen.view.feed(numbered(0, 40))
    desktop.screen.point(_OFF, 1)
    desktop.screen.button(down=False)
    assert desktop.opened == []


def test_a_link_click_starts_no_selection(desktop: _Desktop) -> None:
    desktop.hold()
    desktop.screen.point(_ON, 1)
    desktop.screen.button(down=True)
    desktop.screen.point(_ON + 6, 1)
    assert not desktop.screen.view.screen.dragging


def test_a_click_off_a_link_opens_nothing(desktop: _Desktop) -> None:
    desktop.hold()
    desktop.click(_OFF)
    assert desktop.opened == []


def test_the_program_gets_neither_press_nor_release(desktop: _Desktop) -> None:
    desktop.screen.view.feed(_MOUSE_PROGRAM)
    desktop.screen.point(_ON, 1)
    desktop.hold()
    desktop.sent.clear()
    desktop.screen.button(down=True)
    desktop.screen.button(down=False)
    desktop.screen.frame()
    assert (desktop.opened, desktop.sent) == ([_URL], [])


def test_the_release_stays_with_the_link_when_the_modifier_lifts(
    desktop: _Desktop,
) -> None:
    desktop.screen.view.feed(_MOUSE_PROGRAM)
    desktop.screen.point(_ON, 1)
    desktop.hold()
    desktop.sent.clear()
    desktop.screen.button(down=True)
    desktop.hold(down=False)
    desktop.screen.button(down=False)
    assert (desktop.opened, desktop.sent) == ([_URL], [])


def test_the_program_keeps_every_other_ctrl_click(desktop: _Desktop) -> None:
    desktop.screen.view.feed(_MOUSE_PROGRAM)
    desktop.screen.point(_OFF, 1)
    desktop.hold()
    desktop.sent.clear()
    desktop.screen.button(down=True)
    desktop.screen.button(down=False)
    assert desktop.sent == [b"\x1b[<16;3;2M", b"\x1b[<16;3;2m"]


def test_the_program_keeps_a_plain_click_on_a_link(desktop: _Desktop) -> None:
    desktop.screen.view.feed(_MOUSE_PROGRAM)
    desktop.screen.point(_ON, 1)
    desktop.sent.clear()
    desktop.screen.button(down=True)
    desktop.screen.button(down=False)
    assert (desktop.opened, len(desktop.sent)) == ([], 2)


def test_a_plain_drag_over_a_link_selects_and_copies(desktop: _Desktop) -> None:
    desktop.screen.point(5, 1)
    desktop.screen.button(down=True)
    desktop.screen.point(9, 1)
    desktop.screen.button(down=False)
    assert (desktop.screen.clipboard, desktop.opened) == (["https"], [])


def test_a_drag_already_begun_is_no_link_click(desktop: _Desktop) -> None:
    desktop.screen.point(5, 1)
    desktop.screen.button(down=True)
    desktop.hold()
    desktop.screen.point(9, 1)
    assert desktop.underlined == ()
    desktop.screen.button(down=False)
    assert (desktop.screen.clipboard, desktop.opened) == (["https"], [])


def test_a_link_in_scrolled_back_text_opens(desktop: _Desktop) -> None:
    desktop.screen.view.feed(numbered(0, 200))
    desktop.screen.frame()
    desktop.screen.view.screen.scroll_by(-500)
    desktop.screen.frame()
    desktop.hold()
    desktop.click(_ON)
    assert desktop.opened == [_URL]


def test_a_release_the_terminal_never_saw_opens_nothing(desktop: _Desktop) -> None:
    desktop.hold()
    desktop.screen.point(_ON, 1)
    desktop.screen.button(down=True)
    desktop.screen.shown = False
    desktop.screen.button(down=False)
    desktop.screen.shown = True
    desktop.screen.frame()
    assert desktop.opened == []


def test_the_click_after_an_unseen_release_still_works(desktop: _Desktop) -> None:
    desktop.hold()
    desktop.screen.point(_ON, 1)
    desktop.screen.button(down=True)
    desktop.screen.shown = False
    desktop.screen.button(down=False)
    desktop.screen.shown = True
    desktop.click(_ON)
    assert desktop.opened == [_URL]


@pytest.mark.parametrize(
    ("key", "opened"),
    [(imgui.Key.mod_super, [_URL]), (imgui.Key.mod_ctrl, [])],
    ids=["cmd", "physical-ctrl"],
)
def test_macos_takes_cmd(desktop: _Desktop, key: imgui.Key, opened: list[str]) -> None:
    imgui.get_io().config_mac_osx_behaviors = True
    desktop.hold(key)
    desktop.click(_ON)
    assert desktop.opened == opened


def test_the_displays_terminals_open_links_in_the_desktop_browser(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened: list[str] = []

    def browser(url: str) -> bool:
        opened.append(url)
        return True

    monkeypatch.setattr(webbrowser, "open", browser)
    monkeypatch.setattr(BrowserOpener, "on_daemon_thread", staticmethod(_inline))
    monkeypatch.setattr(RemoteSessions, "_pools", RemoteSessions._pools)
    monkeypatch.setattr(LinkGesture, "_browser", LinkGesture._browser)
    RenderLoop()
    view = RemoteSessions.get("shell").view
    with shown(monkeypatch, view) as screen:
        view.feed(_LINE.encode())
        screen.frame()
        desktop = _Desktop(screen, opened)
        desktop.hold()
        desktop.click(_ON)
    assert opened == [_URL]


_PATH_LINE = "\r\nsee src/app.py:12 now"  # on row 2
_PATH_SPAN = (2, 4, 16)


def _show_path(desktop: _Desktop, *, is_heard: bool = True) -> None:
    desktop.screen.view.feed(_PATH_LINE.encode())
    desktop.screen.view.links.offer_paths(is_heard=is_heard)
    desktop.screen.frame()
    desktop.hold()


def test_the_modifier_underlines_a_path(desktop: _Desktop) -> None:
    _show_path(desktop)
    desktop.screen.point(9, 2)
    assert desktop.underlined == (_PATH_SPAN,)


def test_a_path_nothing_answers_is_not_underlined(desktop: _Desktop) -> None:
    _show_path(desktop, is_heard=False)
    desktop.screen.point(9, 2)
    assert desktop.underlined == ()


def test_a_clicked_path_is_taken_once_and_opens_no_browser(
    desktop: _Desktop,
) -> None:
    _show_path(desktop)
    desktop.click(9, 2)
    links = desktop.screen.view.links
    assert (links.take_path(), links.take_path()) == ("src/app.py:12", "")
    assert desktop.opened == []


def test_a_web_address_still_goes_to_the_browser(desktop: _Desktop) -> None:
    _show_path(desktop)
    desktop.click(_ON)
    assert (desktop.opened, desktop.screen.view.links.take_path()) == ([_URL], "")


def test_a_frame_with_the_modifier_up_reads_no_screen(
    desktop: _Desktop, monkeypatch: pytest.MonkeyPatch
) -> None:
    desktop.screen.view.feed(_PATH_LINE.encode())
    desktop.screen.view.links.offer_paths(is_heard=True)
    looked = Mock(return_value=None)
    monkeypatch.setattr(ScreenLinks, "at", looked)
    desktop.screen.point(9, 2)
    assert looked.call_count == 0
