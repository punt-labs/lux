"""The cursor a terminal draws: where, what shape, whether, and what colour."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from imgui_bundle import ImVec2, imgui

from punt_lux.display.terminal.painter import CellGrid, Painter, rgba
from punt_lux.display.terminal.view import TerminalView
from punt_lux.display.theme.lux_theme import LuxTheme

_BLACK = LuxTheme.black_is_black().terminal
_GRID = CellGrid(ImVec2(0, 0), 10.0, 20.0)


def _view(data: bytes) -> TerminalView:
    view = TerminalView(colours=_BLACK)
    view.feed(data)
    view.state.update()
    return view


def _drawn(
    monkeypatch: pytest.MonkeyPatch, data: bytes, *, focused: bool
) -> list[tuple[str, tuple[float, float], tuple[float, float], int]]:
    """The cursor's draw calls, the rectangles after the window fill."""
    dl = MagicMock()
    monkeypatch.setattr(imgui, "get_window_draw_list", lambda: dl)
    monkeypatch.setattr(imgui, "get_window_pos", lambda: ImVec2(0, 0))
    monkeypatch.setattr(imgui, "get_window_size", lambda: ImVec2(800, 480))
    Painter(_BLACK).paint(_view(data).state, _GRID, focused=focused)
    return [
        (name, (args[0].x, args[0].y), (args[1].x, args[1].y), args[2])
        for name, args, _ in [c for c in dl.method_calls if "rect" in c[0]][1:]
    ]


@pytest.mark.parametrize(
    ("data", "call", "start", "end", "alpha"),
    [
        (b"ab\x1b[2 q", "add_rect_filled", (20, 0), (30, 20), 0x90),
        (b"ab\x1b[6 q", "add_rect_filled", (20, 0), (22, 20), 0xC0),
        (b"ab\x1b[4 q", "add_rect_filled", (20, 18), (30, 20), 0xC0),
    ],
    ids=["block", "bar", "underline"],
)
def test_a_focused_cursor_is_drawn_in_its_shape(
    monkeypatch: pytest.MonkeyPatch,
    data: bytes,
    call: str,
    start: tuple[int, int],
    end: tuple[int, int],
    alpha: int,
) -> None:
    drawn = _drawn(monkeypatch, data, focused=True)

    assert drawn == [(call, start, end, rgba(_BLACK.cursor, alpha))]


def test_an_unfocused_cursor_is_an_outline(monkeypatch: pytest.MonkeyPatch) -> None:
    drawn = _drawn(monkeypatch, b"ab\x1b[6 q", focused=False)

    assert drawn == [("add_rect", (20, 0), (30, 20), rgba(_BLACK.cursor, 0xC0))]


def test_a_hidden_cursor_is_not_drawn(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _drawn(monkeypatch, b"ab\x1b[?25l", focused=True) == []


def test_the_cursor_knows_its_cell_shape_and_theme_colour() -> None:
    cursor = _view(b"ab\r\nc\x1b[4 q").state.cursor

    assert (cursor.visible, cursor.cell, cursor.shape) == (True, (1, 1), "underline")
    assert cursor.colour == _BLACK.cursor


def test_a_cursor_colour_the_program_set_wins() -> None:
    assert _view(b"\x1b]12;#405060\x07").state.cursor.colour == (0x40, 0x50, 0x60)


def test_a_hidden_cursor_says_so() -> None:
    assert not _view(b"\x1b[?25l").state.cursor.visible
