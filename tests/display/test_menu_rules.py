"""The menu separator's width and the Lux menu name's weight."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

from punt_lux.display.fonts import FontLoader
from punt_lux.display.menus.bar_ink import BarInk
from punt_lux.display.menus.entries import MenuSeparator


class _Popup:
    """A popup at (100, 50), 210 wide, recording the rule painted in it."""

    StyleVar_ = SimpleNamespace(item_spacing=SimpleNamespace(value=1))
    Col_ = SimpleNamespace(separator=SimpleNamespace(value=2))

    def __init__(self) -> None:
        self.rects: list[tuple[float, float, float, float]] = []

    def get_style(self) -> Any:
        return SimpleNamespace(item_spacing=SimpleNamespace(x=8.0))

    def get_window_pos(self) -> Any:
        return SimpleNamespace(x=100.0, y=50.0)

    def get_window_width(self) -> float:
        return 210.0

    def get_cursor_screen_pos(self) -> Any:
        return SimpleNamespace(x=114.0, y=90.0)

    def get_window_draw_list(self) -> Any:
        return self

    def push_clip_rect_full_screen(self) -> None: ...

    def pop_clip_rect(self) -> None: ...

    def add_rect_filled(
        self, low: tuple[float, float], high: tuple[float, float], _colour: object
    ) -> None:
        self.rects.append((*low, *high))

    def __getattr__(self, name: str) -> Any:
        return self._nothing

    @staticmethod
    def _nothing(*_: object) -> float:
        return 0.0


class _OpenMenu:
    """ImGui as it is while a menu is dropped down."""

    @staticmethod
    def is_popup_open(_name: str) -> bool:
        return True


def test_a_separator_runs_the_menus_inner_width_four_px_from_each_side() -> None:
    popup = _Popup()

    MenuSeparator().render(popup)

    # 1 px of border and 4 px of room inside each edge.
    assert popup.rects == [(105.0, 90.0, 305.0, 91.0)]


def test_the_lux_name_is_bold_and_the_others_are_not() -> None:
    ink = BarInk(cast("Any", _OpenMenu()))

    assert type(ink.over("Lux", "Lux")) is type(FontLoader.header_face())
    assert type(ink.over("Help", "Help")) is not type(FontLoader.header_face())
