"""Finishing a mouse selection copies it; a click that selects nothing does not."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Self, final
from unittest.mock import Mock

import pytest
from imgui_bundle import ImVec2, imgui

from punt_lux.display.terminal.painter import CellGrid, Painter
from punt_lux.display.terminal.view import TerminalView


@final
class _Screen:
    """One terminal in a real ImGui window, with a recording system clipboard."""

    view: TerminalView
    clipboard: list[str]
    _paint: Mock

    def __new__(cls, view: TerminalView, paint: Mock) -> Self:
        self = super().__new__(cls)
        self.view, self._paint = view, paint
        self.clipboard = []
        return self

    def frame(self, frames: int = 2) -> None:
        for _ in range(frames):
            imgui.get_io().delta_time = 1 / 60
            imgui.new_frame()
            imgui.set_next_window_pos(ImVec2(0, 0))
            imgui.set_next_window_size(ImVec2(700, 600))
            imgui.begin("terminal window")
            self.view.render_in_child("terminal", ImVec2(0, 300))
            imgui.end()
            imgui.render()

    def point(self, col: int, row: int = 0, *, dx: float = 0.5) -> None:
        """Move the pointer to ``dx`` of the way across a cell."""
        grid: CellGrid = self._paint.call_args.args[1]
        imgui.get_io().add_mouse_pos_event(
            grid.origin.x + (col + dx) * grid.cell_w,
            grid.origin.y + (row + 0.5) * grid.cell_h,
        )
        self.frame()

    def button(self, *, down: bool) -> None:
        imgui.get_io().add_mouse_button_event(0, down)
        self.frame()

    def drag(self, *cols: int) -> None:
        self.point(cols[0])
        self.button(down=True)
        for col in cols[1:]:
            self.point(col)
        self.button(down=False)

    def clicks(self, count: int, col: int) -> None:
        self.point(col)
        for _ in range(count):
            self.button(down=True)
            self.button(down=False)


@pytest.fixture
def screen(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Screen]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = ImVec2(800, 700)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    paint = Mock()
    monkeypatch.setattr(Painter, "paint", paint)
    view = TerminalView()
    screen = _Screen(view, paint)
    monkeypatch.setattr(imgui, "set_clipboard_text", screen.clipboard.append)
    screen.frame()
    view.feed(b"alpha bravo charlie")
    screen.frame()
    try:
        yield screen
    finally:
        view.close()
        imgui.destroy_context()


def test_a_finished_drag_copies_its_text(screen: _Screen) -> None:
    screen.drag(0, 4, 10)
    assert screen.clipboard == ["alpha bravo"]


def test_a_drag_keeps_its_highlight(screen: _Screen) -> None:
    screen.drag(0, 10)
    assert screen.view.screen.selected == "alpha bravo"


def test_nothing_is_copied_before_the_button_comes_up(screen: _Screen) -> None:
    screen.point(0)
    screen.button(down=True)
    screen.point(10)
    assert screen.clipboard == []


def test_a_double_click_copies_the_word(screen: _Screen) -> None:
    screen.clicks(2, 7)
    assert screen.clipboard == ["bravo"]


def test_a_triple_click_ends_on_the_line(screen: _Screen) -> None:
    screen.clicks(3, 7)
    assert screen.clipboard[-1] == "alpha bravo charlie"


def test_a_plain_click_copies_nothing(screen: _Screen) -> None:
    screen.clicks(1, 3)
    assert screen.clipboard == []


def test_a_drag_that_never_left_its_cell_copies_nothing(screen: _Screen) -> None:
    screen.point(3, dx=0.1)
    screen.button(down=True)
    screen.point(3, dx=0.9)
    screen.button(down=False)
    assert screen.clipboard == []


def test_a_drag_back_to_its_start_copies_only_that_cell(screen: _Screen) -> None:
    screen.drag(6, 10, 6)
    assert screen.clipboard == ["b"]


def test_the_copy_chord_still_copies(screen: _Screen) -> None:
    screen.drag(0, 4)
    screen.clipboard.clear()
    io = imgui.get_io()
    io.add_key_event(imgui.Key.mod_ctrl, True)
    io.add_key_event(imgui.Key.mod_shift, True)
    screen.frame()
    io.add_key_event(imgui.Key.c, True)
    screen.frame(1)
    assert screen.clipboard == ["alpha"]


def _top_line(screen: _Screen) -> str:
    return "".join(run.text for run in screen.view.state.rows[0].runs)


def _scrolled_back(screen: _Screen) -> str:
    """Fill past one screen, select, page back; return the live top line."""
    screen.view.feed(b"".join(b"\r\nline %d" % n for n in range(200)))
    screen.frame()
    live = _top_line(screen)
    screen.drag(0, 3)
    io = imgui.get_io()
    io.add_key_event(imgui.Key.mod_shift, True)
    screen.frame()
    io.add_key_event(imgui.Key.page_up, True)
    screen.frame()
    io.add_key_event(imgui.Key.page_up, False)
    io.add_key_event(imgui.Key.mod_shift, False)
    screen.frame()
    return live


def test_shift_page_up_scrolls_back(screen: _Screen) -> None:
    live = _scrolled_back(screen)
    assert _top_line(screen) != live


def test_typing_returns_to_the_live_screen(screen: _Screen) -> None:
    live = _scrolled_back(screen)
    imgui.get_io().add_input_character(ord("x"))
    screen.frame(3)
    assert _top_line(screen) == live


def _hold(key: imgui.Key, *, down: bool) -> None:
    imgui.get_io().add_key_event(key, down)


def _shift_drag_in_a_mouse_program(screen: _Screen) -> list[bytes]:
    """Shift+drag over "alpha" while the program tracks the mouse; still held."""
    screen.view.feed(b"\x1b[?1002h\x1b[?1006h")
    sent: list[bytes] = []
    screen.view.on_input = sent.append
    screen.point(0)
    _hold(imgui.Key.mod_shift, down=True)
    screen.button(down=True)
    screen.point(4)
    return sent


def _click_outside(screen: _Screen) -> None:
    imgui.get_io().add_mouse_pos_event(400, 500)
    screen.frame()
    screen.button(down=True)
    screen.button(down=False)


@pytest.mark.parametrize("together", [False, True], ids=["shift-first", "same-frame"])
def test_a_shift_drag_copies_however_shift_comes_up(
    screen: _Screen, *, together: bool
) -> None:
    sent = _shift_drag_in_a_mouse_program(screen)
    imgui.get_io().config_input_trickle_event_queue = False
    _hold(imgui.Key.mod_shift, down=False)
    if not together:
        screen.frame()
    screen.button(down=False)
    assert (screen.clipboard, sent) == (["alpha"], [])


@pytest.mark.parametrize("together", [False, True], ids=["shift-first", "same-frame"])
def test_a_click_outside_later_leaves_the_clipboard(
    screen: _Screen, *, together: bool
) -> None:
    _shift_drag_in_a_mouse_program(screen)
    imgui.get_io().config_input_trickle_event_queue = False
    _hold(imgui.Key.mod_shift, down=False)
    if not together:
        screen.frame()
    screen.button(down=False)
    screen.clipboard.clear()
    _click_outside(screen)
    assert screen.clipboard == []


def _numbered(first: int, last: int) -> bytes:
    return b"".join(b"\r\nline %d" % n for n in range(first, last))


def test_a_click_while_output_scrolls_copies_nothing(screen: _Screen) -> None:
    screen.view.feed(_numbered(100, 300))
    screen.point(3)
    screen.button(down=True)
    screen.view.feed(_numbered(300, 303))
    screen.frame()
    screen.button(down=False)
    assert screen.clipboard == []


def test_a_drag_while_output_scrolls_copies_from_the_pressed_text(
    screen: _Screen,
) -> None:
    screen.view.feed(_numbered(100, 300))
    screen.frame()
    top = int(_top_line(screen).split()[1])
    screen.point(0)
    screen.button(down=True)
    screen.view.feed(_numbered(300, 303))
    screen.frame()
    screen.point(5)
    screen.button(down=False)
    lines = [f"line {top + n}" for n in range(3)]
    assert screen.clipboard == ["\n".join([*lines, f"line {top + 3}"[:6]])]
