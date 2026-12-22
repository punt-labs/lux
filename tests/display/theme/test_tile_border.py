"""TileBorder pushes the theme's border for a tile and pops it after."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.theme.tile_border import TileBorder


class _Imgui:
    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []
        self.Col_ = SimpleNamespace(border=SimpleNamespace(value=5))
        self.StyleVar_ = SimpleNamespace(
            window_border_size=SimpleNamespace(value=1),
            window_rounding=SimpleNamespace(value=2),
        )

    def push_style_color(self, which: int, colour: object) -> None:
        self.calls.append(("colour", (which, colour)))

    def push_style_var(self, which: int, value: float) -> None:
        self.calls.append(("var", (which, value)))

    def pop_style_var(self, count: int) -> None:
        self.calls.append(("pop_var", count))

    def pop_style_color(self) -> None:
        self.calls.append(("pop_colour", 1))


def _run(*, is_selected: bool) -> list[tuple[str, object]]:
    imgui = _Imgui()
    with TileBorder(cast("Any", imgui), LuxTheme.minimal(), is_selected=is_selected):
        pass
    return imgui.calls


def test_selected_tile_gets_the_bright_two_pixel_square_border() -> None:
    calls = _run(is_selected=True)
    assert calls[0] == ("colour", (5, LuxTheme.minimal().active_border.as_tuple()))
    assert ("var", (1, 2.0)) in calls
    assert ("var", (2, 0.0)) in calls


def test_other_tiles_get_the_dim_border() -> None:
    calls = _run(is_selected=False)
    assert calls[0] == ("colour", (5, LuxTheme.minimal().inactive_border.as_tuple()))


def test_every_push_is_popped() -> None:
    calls = _run(is_selected=True)
    assert calls[-2:] == [("pop_var", 2), ("pop_colour", 1)]
