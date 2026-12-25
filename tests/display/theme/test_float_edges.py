"""A float without a title bar gets its shadow but no title hairline."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

from punt_lux.display.theme.float_border import FloatBorder
from punt_lux.display.theme.lux_theme import LuxTheme


class _Draw:
    def __init__(self) -> None:
        self.lines = 0
        self.rects = 0

    def push_clip_rect(self, *_args: object, **_kwargs: object) -> None: ...

    def pop_clip_rect(self) -> None: ...

    def add_rect_filled(self, *_args: object) -> None:
        self.rects += 1

    def add_line(self, *_args: object) -> None:
        self.lines += 1


class _Imgui:
    def __init__(self) -> None:
        self.draw = _Draw()

    @staticmethod
    def ImVec2(x: float, y: float) -> Any:  # noqa: N802 - ImGui's name
        return SimpleNamespace(x=x, y=y)

    def get_window_pos(self) -> Any:
        return self.ImVec2(0.0, 0.0)

    def get_window_size(self) -> Any:
        return self.ImVec2(200.0, 100.0)

    def get_window_width(self) -> float:
        return 200.0

    def get_color_u32(self, _colour: object) -> int:
        return 0

    def get_window_draw_list(self) -> _Draw:
        return self.draw


def test_a_titleless_float_is_shadowed_and_not_ruled() -> None:
    imgui = _Imgui()
    border = FloatBorder(cast("Any", imgui), LuxTheme.dark().palette, is_selected=False)

    border.paint_edges(has_title=False, casts_shadow=True)

    assert imgui.draw.rects > 0
    assert imgui.draw.lines == 0


def test_a_see_through_float_casts_no_shadow() -> None:
    imgui = _Imgui()
    border = FloatBorder(cast("Any", imgui), LuxTheme.dark().palette, is_selected=False)

    border.paint_edges(has_title=True, casts_shadow=False)

    assert imgui.draw.rects == 0
    assert imgui.draw.lines == 1
