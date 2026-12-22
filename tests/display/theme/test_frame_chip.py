"""FrameChip: a tile's hover chip, shown in the top strip, whose buttons act."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

from punt_lux.display.theme.frame_chip import FrameChip
from punt_lux.display.theme.lux_theme import LuxTheme

Point = tuple[float, float]
Rect = tuple[Point, Point]


def _vec(x: float, y: float) -> Any:
    return SimpleNamespace(x=x, y=y)


class _Imgui:
    """A scripted ImGui over a 400 px wide tile at (100, 50) and a pointer."""

    ImVec2 = staticmethod(_vec)

    def __init__(self, pointer: Point, *, clicked: bool = True) -> None:
        self._pointer = pointer
        self._clicked = clicked
        self.rects: list[Rect] = []
        self.texts: list[str] = []

    def get_style(self) -> Any:
        return SimpleNamespace(frame_padding=SimpleNamespace(x=4.0, y=3.0))

    def get_font_size(self) -> float:
        return 14.0

    def calc_text_size(self, text: str) -> Any:
        return SimpleNamespace(x=7.0 * len(text), y=14.0)

    def get_window_pos(self) -> Any:
        return SimpleNamespace(x=100.0, y=50.0)

    def get_window_width(self) -> float:
        return 400.0

    def get_foreground_draw_list(self) -> Any:
        return self

    def add_text(self, _pos: object, _colour: object, text: str) -> None:
        self.texts.append(text)

    def add_rect_filled(self, _low: object, _high: object, _colour: object) -> None:
        return None

    def get_color_u32(self, _colour: object) -> int:
        return 0

    def is_mouse_hovering_rect(self, low: Any, high: Any) -> bool:
        self.rects.append(((low.x, low.y), (high.x, high.y)))
        px, py = self._pointer
        return bool(low.x <= px <= high.x and low.y <= py <= high.y)

    def is_mouse_clicked(self, _button: int) -> bool:
        return self._clicked


def _paint(
    pointer: Point, *, offers_end: bool = True, clicked: bool = True
) -> tuple[str, _Imgui]:
    imgui = _Imgui(pointer, clicked=clicked)
    chip = FrameChip(cast("Any", imgui), LuxTheme.minimal())
    return chip.paint("Build log", offers_end=offers_end), imgui


def _centre(rect: Rect) -> Point:
    (x0, y0), (x1, y1) = rect
    return ((x0 + x1) / 2, (y0 + y1) / 2)


def _button_centres(*, offers_end: bool = True) -> list[Point]:
    """Return the buttons' centres, read off a paint with the pointer in the strip."""
    imgui = _paint((300.0, 60.0), offers_end=offers_end)[1]
    return [_centre(r) for r in imgui.rects[1:]]


def test_the_pointer_in_the_tile_body_shows_no_chip() -> None:
    gesture, imgui = _paint((300.0, 300.0))
    assert gesture == "none"
    assert imgui.texts == []


def test_the_pointer_in_the_top_strip_shows_the_chip() -> None:
    gesture, imgui = _paint((120.0, 60.0))
    assert gesture == "none"
    assert imgui.texts == ["Build log", "\u2013", "\u00d7"]


def test_clicking_the_cross_ends_the_frame() -> None:
    assert _paint(_button_centres()[1])[0] == "ended"


def test_clicking_the_dash_docks_the_frame() -> None:
    assert _paint(_button_centres()[0])[0] == "minimized"


def test_hovering_a_button_without_a_click_is_no_gesture() -> None:
    assert _paint(_button_centres()[1], clicked=False)[0] == "none"


def test_a_frame_that_cannot_be_ended_has_no_cross() -> None:
    centres = _button_centres(offers_end=False)
    gesture, imgui = _paint(centres[0], offers_end=False, clicked=False)
    assert gesture == "none"
    assert imgui.texts == ["Build log", "\u2013"]
