"""A frame the user placed stays on screen when Lux resizes it, however it got there."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, get_args

import pytest
from imgui_bundle import imgui

from tests.display.test_font_refit_real_imgui import (
    _LOG,
    _LONG_TABLE,
    _MARKDOWN,
    _ONE_INCH,
    _TABLE,
    _TEXT,
    _Desk,
    _picture,
    desk,
    pixels_per_inch,
    start,
    textures,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from tests.display.images.painted_picture import FakeTextures

__all__ = ["desk", "pixels_per_inch", "start", "textures"]

type _History = Literal[
    "dragged-inside",
    "dragged-over-edge",
    "content-grew",
    "window-shrank",
    "window-shrank-and-grew",
    "restarted",
    "dragged-over-edge-and-restarted",
]
type _Cause = Literal["font", "swap"]
type _Direction = Literal["left-right", "up-down"]

# Where a frame of 136 by 89 or 186 by 229 points goes in a window of 1000 by 800.
_INSIDE: dict[_Direction, tuple[float, float]] = {
    "left-right": (800.0, 200.0),
    "up-down": (200.0, 515.0),
}
_OVER: dict[_Direction, tuple[float, float]] = {
    "left-right": (900.0, 200.0),
    "up-down": (200.0, 620.0),
}
# Content widens an open frame by its scrollbar alone, so it starts near the edge.
_ROOM_FOR_LESS: dict[_Direction, tuple[float, float]] = {
    "left-right": (860.0, 200.0),
    "up-down": (200.0, 515.0),
}
# So small that the frame would be out of sight, where ImGui moves it itself.
_SMALL: dict[_Direction, tuple[float, float]] = {
    "left-right": (600.0, 800.0),
    "up-down": (1000.0, 400.0),
}


def _resize_window(desk: _Desk, size: tuple[float, float]) -> None:
    """Resize the window as a hand on its corner does, a few points at a time."""
    io = imgui.get_io()
    x, y = io.display_size.x, io.display_size.y
    for step in range(1, 11):
        part = step / 10.0
        io.display_size = imgui.ImVec2(
            x + (size[0] - x) * part, y + (size[1] - y) * part
        )
        desk.paint(1)
    desk.paint()


def _axis(direction: _Direction) -> int:
    return 0 if direction == "left-right" else 1


@_ONE_INCH
@pytest.mark.parametrize("direction", get_args(_Direction.__value__))
@pytest.mark.parametrize("cause", get_args(_Cause.__value__))
@pytest.mark.parametrize("history", get_args(_History.__value__))
def test_a_refit_moves_a_frame_only_off_edges_the_user_did_not_choose(
    start: Callable[[], _Desk],
    textures: FakeTextures,
    tmp_path: Path,
    history: _History,
    cause: _Cause,
    direction: _Direction,
) -> None:
    axis = _axis(direction)
    small = _picture(tmp_path, 160, 120)
    is_hung = history in ("dragged-over-edge", "dragged-over-edge-and-restarted")
    shown = (_TEXT,) if history == "content-grew" else (small,)
    desk = start()
    desk.show("old", *shown)
    places = _ROOM_FOR_LESS if history == "content-grew" else _INSIDE
    to = (_OVER if is_hung else places)[direction]
    placed = desk.drag_title("old", to)
    assert placed == to
    assert (desk.nearest_inside("old", to) == to) is not is_hung

    match history:
        case "content-grew":
            desk.show("old", _TEXT, _LOG, _MARKDOWN)
            assert desk.place("old") == placed  # growth alone moves nothing
            assert desk.nearest_inside("old", placed)[axis] < placed[axis]
        case "window-shrank":
            _resize_window(desk, _SMALL[direction])
            assert desk.nearest_inside("old", desk.place("old"))[axis] < placed[axis]
        case "window-shrank-and-grew":
            _resize_window(desk, _SMALL[direction])
            _resize_window(desk, (1000.0, 800.0))
        case "restarted" | "dragged-over-edge-and-restarted":
            desk = start()
            desk.show("old", *shown)
        case _:
            pass
    before = desk.place("old")

    if cause == "font":
        desk.take(24.0)
    elif history == "content-grew":
        desk.show("old", _picture(tmp_path, 1600, 1000))
    else:
        desk.show("old", _LONG_TABLE)

    after, inside = desk.place("old"), desk.nearest_inside("old", before)
    if history == "dragged-over-edge":
        assert after[axis] == before[axis] == placed[axis]
        assert after[1 - axis] == inside[1 - axis]
    else:
        # A restart shows the whole frame, so the edge it hung over is forgotten.
        assert after == inside
        assert inside[axis] < placed[axis]


@_ONE_INCH
@pytest.mark.parametrize("cause", get_args(_Cause.__value__))
def test_a_shrinking_window_leaves_an_edge_the_user_chose_alone(
    desk: _Desk, textures: FakeTextures, tmp_path: Path, cause: _Cause
) -> None:
    desk.show("old", _picture(tmp_path, 160, 120))
    desk.drag_title("old", (900.0, 480.0))
    _resize_window(desk, (1000.0, 600.0))
    before = desk.place("old")

    if cause == "font":
        desk.take(24.0)
    else:
        desk.show("old", _TABLE)

    assert desk.place("old")[0] == before[0] == 900.0
    assert desk.place("old")[1] == desk.nearest_inside("old", before)[1]


@_ONE_INCH
def test_a_frame_that_outgrew_the_screen_is_kept_inside_once_it_fits(
    desk: _Desk, textures: FakeTextures, tmp_path: Path
) -> None:
    desk.show("old", _picture(tmp_path, 160, 120))
    desk.drag_title("old", _INSIDE["up-down"])
    _resize_window(desk, (1000.0, 200.0))
    desk.take(24.0)  # taller than what is left of the window
    _resize_window(desk, (1000.0, 500.0))
    before = desk.place("old")

    desk.show("old", _LONG_TABLE)

    assert desk.place("old") == desk.nearest_inside("old", before)


@_ONE_INCH
def test_dragging_a_frame_that_grew_makes_its_new_place_the_users(
    desk: _Desk, textures: FakeTextures
) -> None:
    desk.show("old", _TEXT)
    desk.drag_title("old", (200.0, 600.0))
    desk.show("old", _TEXT, _TABLE)
    moved = desk.drag_title("old", (240.0, 620.0))
    assert desk.nearest_inside("old", moved) != moved

    desk.take(17.0)

    assert desk.place("old") == moved


@_ONE_INCH
def test_clicking_a_frame_that_grew_does_not_make_its_place_the_users(
    desk: _Desk, textures: FakeTextures
) -> None:
    desk.show("old", _TEXT)
    moved = desk.drag_title("old", (200.0, 600.0))
    desk.show("old", _TEXT, _TABLE)
    desk.click(moved[0] + 60.0, moved[1] + 8.0)

    desk.take(17.0)

    assert desk.place("old") == desk.nearest_inside("old", moved) != moved


@_ONE_INCH
def test_a_swap_as_the_user_lets_go_over_an_edge_leaves_the_frame_there(
    desk: _Desk, textures: FakeTextures, tmp_path: Path
) -> None:
    desk.show("old", _picture(tmp_path, 160, 120))
    x, y = desk.place("old")
    io = imgui.get_io()
    io.add_mouse_pos_event(x + 60.0, y + 8.0)
    desk.paint(2)
    io.add_mouse_button_event(0, True)
    desk.paint(2)
    io.add_mouse_pos_event(960.0, 308.0)
    desk.display.show_wire("old", _TABLE, title="Report")
    desk.paint(1)
    io.add_mouse_button_event(0, False)
    desk.paint()

    assert desk.place("old") == (900.0, 300.0)


@_ONE_INCH
@pytest.mark.parametrize("refit", ["font", "swap"])
@pytest.mark.parametrize("to_x", [150.0, -300.0, 800.0], ids=["in", "left", "right"])
def test_a_drag_in_progress_goes_on_through_a_refit(
    desk: _Desk, textures: FakeTextures, tmp_path: Path, refit: str, to_x: float
) -> None:
    io = imgui.get_io()
    io.config_docking_with_shift = True
    desk.show("old", _TABLE)
    x, y = desk.drag_title("old", (100.0, 200.0))
    grip = 380.0 if to_x < 0.0 else 60.0
    io.add_mouse_pos_event(x + grip, y + 8.0)
    desk.paint(2)
    io.add_mouse_button_event(0, True)
    desk.paint(2)
    io.add_mouse_pos_event((x + to_x) / 2.0 + grip, y + 8.0)
    desk.paint(2)

    if refit == "font":
        desk.take(14.0)
    else:
        desk.show("old", _picture(tmp_path, 1600, 1000))
    io.add_mouse_pos_event(to_x + grip, y + 8.0)
    desk.paint(3)
    io.add_mouse_button_event(0, False)
    desk.paint()

    assert desk.place("old") == (to_x, y)
