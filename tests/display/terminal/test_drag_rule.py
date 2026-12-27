"""When a drag has moved, when it ends, and who has the mouse while it is open."""

from __future__ import annotations

import itertools

import pytest
from imgui_bundle import imgui

from tests.display.terminal.imgui_screen import Screen, numbered, screen

__all__ = ["screen"]  # the fixture these tests take

_TRACK_MOUSE = b"\x1b[?1002h\x1b[?1006h"


def _scrollback(screen: Screen) -> int:
    """Fill the history; return the last row."""
    screen.view.feed(numbered(100, 300))
    screen.frame()
    return screen.view.rows - 1


@pytest.mark.parametrize("back", [0, 3], ids=["live", "scrolled-back"])
def test_a_click_under_the_last_row_copies_nothing(screen: Screen, back: int) -> None:
    _scrollback(screen)
    screen.view.screen.scroll_by(-back)
    screen.point_below(2, 3)
    screen.button(down=True)
    screen.button(down=False)
    assert screen.clipboard == []


def test_a_wheel_scroll_under_a_still_pointer_selects(screen: Screen) -> None:
    _scrollback(screen)
    screen.point(0, 5)
    screen.button(down=True)
    screen.wheel(1)
    screen.button(down=False)
    assert [text.count("\n") for text in screen.clipboard] == [3]


def test_a_page_key_scroll_under_a_still_pointer_selects(screen: Screen) -> None:
    _scrollback(screen)
    screen.point(0, 5)
    screen.button(down=True)
    screen.key(imgui.Key.mod_shift, down=True)
    screen.key(imgui.Key.page_up, down=True)
    screen.button(down=False)
    half = -(-screen.view.rows // 2)  # a page key moves half, rounded up
    assert [text.count("\n") for text in screen.clipboard] == [half]


def _shift_drag(screen: Screen) -> list[bytes]:
    """Shift+drag in a program that takes the mouse; the button stays down."""
    screen.view.feed(_TRACK_MOUSE)
    sent: list[bytes] = []
    screen.view.on_input = sent.append
    screen.point(0)
    screen.key(imgui.Key.mod_shift, down=True)
    screen.button(down=True)
    screen.point(4)
    return sent


def _click(screen: Screen) -> None:
    screen.point(6, 6)
    screen.button(down=True)
    screen.button(down=False)


_CLICK = [b"\x1b[<0;7;7M", b"\x1b[<0;7;7m"]


def test_focus_lost_mid_drag_copies_and_frees_the_mouse(screen: Screen) -> None:
    sent = _shift_drag(screen)
    imgui.get_io().add_focus_event(False)
    imgui.get_io().add_mouse_button_event(0, False)
    screen.frame()
    imgui.get_io().add_focus_event(True)
    screen.key(imgui.Key.mod_shift, down=False)
    _click(screen)
    assert (screen.clipboard, sent) == (["alpha"], _CLICK)


@pytest.mark.parametrize("released", [True, False], ids=["released", "still-held"])
def test_hiding_mid_drag_never_copies_after_a_release_unseen(
    screen: Screen, *, released: bool
) -> None:
    sent = _shift_drag(screen)
    screen.shown = False
    screen.frame()
    if released:
        screen.button(down=False)
    screen.shown = True
    screen.frame()
    if not released:
        screen.button(down=False)
    screen.key(imgui.Key.mod_shift, down=False)
    _click(screen)
    expected: list[str] = [] if released else ["alpha"]
    assert (screen.clipboard, sent) == (expected, _CLICK)


def _release_at(screen: Screen, col: int) -> None:
    """Move and release in one frame."""
    screen.hold_input()
    screen.point(col)
    screen.button(down=False)
    screen.deliver()


def test_a_move_in_the_release_frame_copies_up_to_it(screen: Screen) -> None:
    screen.point(0)
    screen.button(down=True)
    _release_at(screen, 10)
    assert screen.clipboard == ["alpha bravo"]


def test_a_fast_drag_copies_to_the_release_cell(screen: Screen) -> None:
    screen.point(0)
    screen.button(down=True)
    screen.point(4)
    _release_at(screen, 10)
    assert screen.clipboard == ["alpha bravo"]


def test_focus_lost_keeps_the_range_last_highlighted(screen: Screen) -> None:
    screen.point(0)
    screen.button(down=True)
    screen.point(4)
    screen.hold_input()
    screen.point(10)
    imgui.get_io().add_focus_event(False)
    screen.button(down=False)
    screen.deliver()
    assert (screen.clipboard, screen.view.screen.selected) == (["alpha"], "alpha")


_STEPS = ("output", "wheel", "move", "back", "edge", "shift-up")


def _take(screen: Screen, step: str, row: int) -> None:
    match step:
        case "output":
            screen.view.feed(numbered(300, 303))
            screen.frame()
        case "wheel":
            screen.wheel(1)
        case "move":
            screen.point(8, row)
        case "back":
            screen.point(2, row)
        case "edge":  # the view is live, so below it there is nothing to scroll
            screen.point_below(2, 40)
        case _:
            screen.key(imgui.Key.mod_shift, down=False)


@pytest.mark.parametrize("together", [False, True], ids=["apart", "with-release"])
@pytest.mark.parametrize("tracking", [True, False], ids=["tracked", "plain"])
@pytest.mark.parametrize(
    "steps",
    [s for n in range(4) for s in itertools.product(_STEPS, repeat=n)],
    ids=lambda steps: ",".join(steps) or "nothing",
)
def test_a_drag_copies_once_if_it_moved_and_keeps_the_mouse(
    screen: Screen, steps: tuple[str, ...], *, tracking: bool, together: bool
) -> None:
    """Pressed on the last row, where only the user can have anything to scroll."""
    row = _scrollback(screen)
    sent: list[bytes] = []
    screen.view.on_input = sent.append
    screen.point(2, row)
    if tracking:
        screen.view.feed(_TRACK_MOUSE)
        screen.key(imgui.Key.mod_shift, down=True)
    screen.button(down=True)
    for step in steps[:-1]:
        _take(screen, step, row)
    if together:
        screen.hold_input()
    for step in steps[-1:]:
        _take(screen, step, row)
    screen.button(down=False)
    screen.deliver()
    during = list(sent)
    screen.key(imgui.Key.mod_shift, down=False)
    sent.clear()
    _click(screen)
    moved = "move" in steps or "wheel" in steps
    nothing: list[bytes] = []
    expected = (int(moved), nothing, _CLICK if tracking else nothing)
    assert (len(screen.clipboard), during, sent) == expected
