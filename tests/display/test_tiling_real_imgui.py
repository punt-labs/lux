"""Tiling through real ImGui: tiles paint apart, keys follow the input owner."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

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


def test_the_newest_frame_takes_the_selection(display: RealImguiPopups) -> None:
    display.show_text("fa")
    display.show_text("fb")
    display.frames(3)

    assert display.layout.selected == display.key("fb")


def test_typed_keys_stay_with_the_input_frame_while_a_text_frame_is_selected(
    display: RealImguiPopups,
) -> None:
    display.show_input("fa")
    display.show_text("fb")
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

    display.layout.set_tiling(on=False)
    display.frames(3)

    assert not display.frame_window("fa").flags & pinned
