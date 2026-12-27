"""Finishing a mouse selection copies it; a click that selects nothing does not."""

from __future__ import annotations

import pytest
from imgui_bundle import imgui

from tests.display.terminal.imgui_screen import Screen, numbered, screen

__all__ = ["screen"]  # the fixture these tests take


def test_a_finished_drag_copies_its_text(screen: Screen) -> None:
    screen.drag(0, 4, 10)
    assert screen.clipboard == ["alpha bravo"]


def test_a_drag_keeps_its_highlight(screen: Screen) -> None:
    screen.drag(0, 10)
    assert screen.view.screen.selected == "alpha bravo"


def test_nothing_is_copied_before_the_button_comes_up(screen: Screen) -> None:
    screen.point(0)
    screen.button(down=True)
    screen.point(10)
    assert screen.clipboard == []


def test_a_double_click_copies_the_word(screen: Screen) -> None:
    screen.clicks(2, 7)
    assert screen.clipboard == ["bravo"]


def test_a_triple_click_ends_on_the_line(screen: Screen) -> None:
    screen.clicks(3, 7)
    assert screen.clipboard[-1] == "alpha bravo charlie"


def test_a_plain_click_copies_nothing(screen: Screen) -> None:
    screen.clicks(1, 3)
    assert screen.clipboard == []


def test_a_drag_that_never_left_its_cell_copies_nothing(screen: Screen) -> None:
    screen.point(3, dx=0.1)
    screen.button(down=True)
    screen.point(3, dx=0.9)
    screen.button(down=False)
    assert screen.clipboard == []


def test_a_drag_back_to_its_start_copies_only_that_cell(screen: Screen) -> None:
    screen.drag(6, 10, 6)
    assert screen.clipboard == ["b"]


@pytest.mark.parametrize(
    ("mac", "held"),
    [
        (False, (imgui.Key.mod_ctrl, imgui.Key.mod_shift)),
        (True, (imgui.Key.mod_super,)),
    ],
    ids=["ctrl-shift-c", "mac-cmd-c"],
)
def test_the_copy_chord_still_copies(
    screen: Screen, *, mac: bool, held: tuple[imgui.Key, ...]
) -> None:
    io = imgui.get_io()
    io.config_mac_osx_behaviors = mac
    screen.drag(0, 4)
    screen.clipboard.clear()
    for key in held:
        io.add_key_event(key, True)
    screen.frame()
    io.add_key_event(imgui.Key.c, True)
    screen.frame(1)
    assert screen.clipboard == ["alpha"]


def _top_line(screen: Screen) -> str:
    return "".join(run.text for run in screen.view.state.rows[0].runs)


def _scrolled_back(screen: Screen) -> str:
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


def test_shift_page_up_scrolls_back(screen: Screen) -> None:
    live = _scrolled_back(screen)
    assert _top_line(screen) != live


def test_typing_returns_to_the_live_screen(screen: Screen) -> None:
    live = _scrolled_back(screen)
    imgui.get_io().add_input_character(ord("x"))
    screen.frame(3)
    assert _top_line(screen) == live


def _hold(key: imgui.Key, *, down: bool) -> None:
    imgui.get_io().add_key_event(key, down)


def _shift_drag_in_a_mouse_program(screen: Screen) -> list[bytes]:
    """Shift+drag over "alpha" while the program tracks the mouse; still held."""
    screen.view.feed(b"\x1b[?1002h\x1b[?1006h")
    sent: list[bytes] = []
    screen.view.on_input = sent.append
    screen.point(0)
    _hold(imgui.Key.mod_shift, down=True)
    screen.button(down=True)
    screen.point(4)
    return sent


def _click_outside(screen: Screen) -> None:
    imgui.get_io().add_mouse_pos_event(400, 500)
    screen.frame()
    screen.button(down=True)
    screen.button(down=False)


@pytest.mark.parametrize("together", [False, True], ids=["shift-first", "same-frame"])
def test_a_shift_drag_copies_however_shift_comes_up(
    screen: Screen, *, together: bool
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
    screen: Screen, *, together: bool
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


def test_a_click_while_output_scrolls_copies_nothing(screen: Screen) -> None:
    screen.view.feed(numbered(100, 300))
    screen.point(3)
    screen.button(down=True)
    screen.view.feed(numbered(300, 303))
    screen.frame()
    screen.button(down=False)
    assert screen.clipboard == []


def test_a_drag_while_output_scrolls_copies_from_the_pressed_text(
    screen: Screen,
) -> None:
    screen.view.feed(numbered(100, 300))
    screen.frame()
    top = int(_top_line(screen).split()[1])
    screen.point(0)
    screen.button(down=True)
    screen.view.feed(numbered(300, 303))
    screen.frame()
    screen.point(5)
    screen.button(down=False)
    lines = [f"line {top + n}" for n in range(3)]
    assert screen.clipboard == ["\n".join([*lines, f"line {top + 3}"[:6]])]
