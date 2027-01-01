"""Tiling through real ImGui: tiles paint apart, keys follow the input owner."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import pytest
from imgui_bundle import imgui

from punt_lux.display.live_context import LiveContext
from punt_lux.display.tiling.tile_action import TileAction
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    popups = RealImguiPopups(monkeypatch)
    yield popups
    popups.destroy()


def _painted(display: RealImguiPopups, frame: str) -> _Box:
    window = display.frame_window(frame)
    return _Box(window.pos.x, window.pos.y, window.size.x, window.size.y)


class _Box:
    """A painted window's rectangle."""

    def __init__(self, x: float, y: float, width: float, height: float) -> None:
        self.x, self.y, self.width, self.height = x, y, width, height

    def overlaps(self, other: _Box) -> bool:
        return not (
            self.x + self.width <= other.x
            or other.x + other.width <= self.x
            or self.y + self.height <= other.y
            or other.y + other.height <= self.y
        )


def test_two_frames_paint_as_non_overlapping_tiles(display: RealImguiPopups) -> None:
    display.show_text("fa")
    display.show_text("fb")
    display.frames(4)

    assert not _painted(display, "fa").overlaps(_painted(display, "fb"))


def test_the_first_frame_keeps_the_selection(display: RealImguiPopups) -> None:
    display.show_text("fa")
    display.show_text("fb")
    display.frames(3)

    assert display.layout.selected == display.key("fa")


def test_typed_keys_stay_with_the_input_frame_while_a_text_frame_is_selected(
    display: RealImguiPopups,
) -> None:
    display.show_input("fa")
    display.show_text("fb")
    display.frames(5)
    display.layout.raised(display.key("fb"))
    display.frames(5)

    assert display.layout.selected == display.key("fb")
    assert display.layout.input_owner == display.key("fa")
    assert display.focused_window_name().endswith("\x1ffa")


def test_tiling_off_frees_the_frames_to_move_and_resize(
    display: RealImguiPopups,
) -> None:
    display.show_text("fa")
    display.frames(3)
    pinned = imgui.WindowFlags_.no_move.value
    assert display.frame_window("fa").flags & pinned

    display.layout.toggle_tiling()
    display.frames(3)

    assert not display.frame_window("fa").flags & pinned


def test_a_click_on_a_checkbox_in_a_tile_that_is_not_the_input_owner_toggles_it(
    display: RealImguiPopups,
) -> None:
    display.show_input("fa")
    display.show_checkbox("fb")
    display.frames(5)
    assert [(e.action, e.element_id) for e in display.placements] == [
        ("room_placement", "fa"),
        ("room_placement", "fb"),
    ]

    display.click_in("fb", dx=20, dy=18)

    assert [e.element_id for e in display.queued] == ["fb-box"]
    assert [e.element_id for e in display.placements] == ["fa", "fb"]


def test_a_frame_hidden_behind_a_full_screen_frame_is_not_begun(
    display: RealImguiPopups,
) -> None:
    display.show_text("fa")
    display.show_text("fb")
    display.frames(4)
    display.layout.raised(display.key("fb"))
    display.frames(3)

    display.layout.apply(TileAction.TOGGLE_FULLSCREEN)
    display.frames(3)

    assert display.frame_window("fb").active
    assert not display.frame_window("fa").active


def test_a_tile_has_no_title_bar_and_a_floating_frame_keeps_its_own(
    display: RealImguiPopups,
) -> None:
    display.show_text("fa")
    display.frames(3)
    no_title = imgui.WindowFlags_.no_title_bar.value
    assert display.frame_window("fa").flags & no_title

    display.layout.toggle_tiling()
    display.frames(3)

    assert not display.frame_window("fa").flags & no_title


def _hovered_window_name() -> str:
    window = cast("imgui.internal.Window | None", LiveContext()._context.hovered_window)
    return window.name if window is not None else ""


def test_content_under_the_chip_is_not_hovered_while_the_chip_shows(
    display: RealImguiPopups,
) -> None:
    display.show_input("fa")
    display.frames(3)
    tile = display.frame_window("fa")
    io = imgui.get_io()
    io.add_mouse_pos_event(tile.pos.x + tile.size.x - 6, tile.pos.y + 6)

    display.frames(4)

    assert "frame_chip" in _hovered_window_name()


def test_the_chip_is_absent_while_the_pointer_is_in_the_tile_body(
    display: RealImguiPopups,
) -> None:
    display.show_input("fa")
    display.frames(3)
    tile = display.frame_window("fa")
    io = imgui.get_io()
    io.add_mouse_pos_event(tile.pos.x + tile.size.x - 6, tile.pos.y + tile.size.y / 2)

    display.frames(4)

    assert "frame_chip" not in _hovered_window_name()


def test_a_click_on_the_chip_body_leaves_typing_with_the_tile(
    display: RealImguiPopups,
) -> None:
    display.show_input("fa")
    display.frames(3)
    tile = display.frame_window("fa")
    io = imgui.get_io()
    io.add_mouse_pos_event(tile.pos.x + tile.size.x - 6, tile.pos.y + 6)
    display.frames(4)
    chip = next(w for w in LiveContext().windows if "frame_chip" in w.name)
    assert display.focused_window_name().endswith("\x1ffa")

    io.add_mouse_pos_event(chip.pos.x, chip.pos.y + chip.size.y / 2)
    display.frames(2)
    io.add_mouse_button_event(0, True)
    display.frames(2)
    io.add_mouse_button_event(0, False)
    display.frames(4)

    assert display.focused_window_name().endswith("\x1ffa")


def test_clicking_info_on_the_chip_opens_the_frame_info_popup(
    display: RealImguiPopups,
) -> None:
    display.show_input("fa")
    display.frames(3)
    tile = display.frame_window("fa")
    io = imgui.get_io()
    io.add_mouse_pos_event(tile.pos.x + tile.size.x - 6, tile.pos.y + 6)
    display.frames(4)
    chip = next(w for w in LiveContext().windows if "frame_chip" in w.name)
    popup = display.info_popup

    # The info button is the chip's first: its centre is a pad and half a glyph in.
    io.add_mouse_pos_event(chip.pos.x + 10, chip.pos.y + chip.size.y / 2)
    display.frames(2)
    io.add_mouse_button_event(0, True)
    display.frames(2)
    io.add_mouse_button_event(0, False)
    display.frames(4)

    assert popup.is_open


def test_clicking_info_on_the_chip_a_second_time_closes_the_popup(
    display: RealImguiPopups,
) -> None:
    display.show_input("fa")
    display.frames(3)
    tile = display.frame_window("fa")
    io = imgui.get_io()
    io.add_mouse_pos_event(tile.pos.x + tile.size.x - 6, tile.pos.y + 6)
    display.frames(4)
    chip = next(w for w in LiveContext().windows if "frame_chip" in w.name)
    popup = display.info_popup

    def click_info() -> None:
        io.add_mouse_pos_event(chip.pos.x + 10, chip.pos.y + chip.size.y / 2)
        display.frames(2)
        io.add_mouse_button_event(0, True)
        display.frames(2)
        io.add_mouse_button_event(0, False)
        display.frames(4)

    click_info()
    assert popup.is_open

    click_info()

    assert not popup.is_open
