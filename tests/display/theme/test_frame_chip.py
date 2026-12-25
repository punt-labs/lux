"""FrameChip: a tile's hover chip, shown in the top strip, whose buttons act."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import pytest

from punt_lux.display.theme.frame_chip import FrameChip
from punt_lux.display.theme.lux_theme import LuxTheme

Point = tuple[float, float]

_INFO = "i##chip_info"
_DASH = "\u2013##chip_dock"
_CROSS = "\u00d7##chip_end"


def _vec(x: float, y: float) -> Any:
    return SimpleNamespace(x=x, y=y)


def _flag() -> Any:
    return SimpleNamespace(value=1)


def _window(name: str, root: Any = None) -> Any:
    window = SimpleNamespace(name=name, root_window=root)
    if root is None:
        window.root_window = window
    return window


_TILE = _window("tile")
_TILE_CHILD = _window("tile/child", _TILE)
_CHIP = _window("##frame_chip")
_FLOATING = _window("floating")
_MENU = _window("##Menu_00")


class _Internal:
    """The ``imgui.internal`` calls the chip makes to keep itself above its tile."""

    def get_current_window(self) -> Any:
        return _TILE

    def bring_window_to_display_front(self, _window: object) -> None:
        return None


class _Imgui:
    """A scripted ImGui over a tile at (100, 50) and a pointer; records the chip."""

    ImVec2 = staticmethod(_vec)
    WindowFlags_ = SimpleNamespace(
        no_decoration=_flag(),
        no_move=_flag(),
        no_saved_settings=_flag(),
        no_focus_on_appearing=_flag(),
        no_nav=_flag(),
    )
    StyleVar_ = SimpleNamespace(
        window_padding=_flag(),
        window_min_size=_flag(),
        window_border_size=_flag(),
        window_rounding=_flag(),
        item_spacing=_flag(),
        frame_padding=_flag(),
        frame_border_size=_flag(),
    )
    Col_ = SimpleNamespace(
        window_bg=_flag(), button=_flag(), button_hovered=_flag(), text=_flag()
    )

    def __init__(
        self,
        pointer: Point,
        *,
        tile_width: float = 400.0,
        pressed: str = "",
        hovered: Any = _TILE,
        released: bool = False,
    ) -> None:
        self._released = released
        self.focused: list[str] = []
        self._pointer = pointer
        self._hovered = hovered
        self._tile_width = tile_width
        self._pressed = pressed
        self.internal = _Internal()
        self.size: Point | None = None
        self.pos: Point | None = None
        self.texts: list[str] = []
        self.buttons: list[str] = []
        self.button_sizes: list[Any] = []
        self.pushed = 0
        self.popped = 0
        self.rules: list[object] = []

    def get_current_context(self) -> Any:
        return SimpleNamespace(hovered_window=self._hovered)

    def get_style(self) -> Any:
        return SimpleNamespace(
            frame_padding=SimpleNamespace(x=4.0, y=3.0),
            item_spacing=SimpleNamespace(x=8.0, y=4.0),
        )

    def get_font_size(self) -> float:
        return 14.0

    def calc_text_size(self, text: str) -> Any:
        return SimpleNamespace(x=7.0 * len(text), y=14.0)

    def get_window_pos(self) -> Any:
        return SimpleNamespace(x=100.0, y=50.0)

    def get_window_width(self) -> float:
        return self._tile_width

    def is_mouse_hovering_rect(self, low: Any, high: Any) -> bool:
        px, py = self._pointer
        return bool(low.x <= px <= high.x and low.y <= py <= high.y)

    def set_next_window_pos(self, pos: Any) -> None:
        self.pos = (pos.x, pos.y)

    def set_next_window_size(self, size: Any) -> None:
        self.size = (size.x, size.y)

    def push_style_var(self, _which: int, _value: object) -> None:
        self.pushed += 1

    def push_style_color(self, _which: int, _value: object) -> None:
        self.pushed += 1

    def pop_style_var(self, count: int) -> None:
        self.popped += count

    def pop_style_color(self, count: int) -> None:
        self.popped += count

    def begin(self, _name: str, _p_open: object, _flags: int) -> tuple[bool, bool]:
        return True, True

    def end(self) -> None:
        return None

    def text(self, text: str) -> None:
        self.texts.append(text)

    def same_line(self) -> None:
        return None

    def is_window_hovered(self) -> bool:
        return self._hovered is not None and self._hovered.name == "##frame_chip"

    def is_mouse_released(self, _button: int) -> bool:
        return self._released

    def set_window_focus(self, name: str) -> None:
        self.focused.append(name)

    def button(self, label: str, size: Any) -> bool:
        self.buttons.append(label)
        self.button_sizes.append(size)
        return label == self._pressed

    def set_cursor_pos(self, _pos: object) -> None:
        return None

    def is_item_hovered(self) -> bool:
        return False

    def get_window_height(self) -> float:
        return 23.0

    def get_color_u32(self, colour: object) -> object:
        return colour

    def get_window_draw_list(self) -> Any:
        return SimpleNamespace(add_rect_filled=self._rule_drawn)

    def _rule_drawn(self, _low: object, _high: object, colour: object) -> None:
        self.rules.append(colour)


def _paint(
    pointer: Point,
    *,
    offers_end: bool = True,
    tile_width: float = 400.0,
    pressed: str = "",
    hovered: Any = _TILE,
    released: bool = False,
) -> tuple[str, _Imgui]:
    imgui = _Imgui(
        pointer,
        tile_width=tile_width,
        pressed=pressed,
        hovered=hovered,
        released=released,
    )
    chip = FrameChip(cast("Any", imgui), LuxTheme.dark())
    return chip.paint(offers_end=offers_end), imgui


_STRIP: Point = (300.0, 60.0)


def test_the_pointer_in_the_tile_body_shows_no_chip() -> None:
    gesture, imgui = _paint((300.0, 300.0))
    assert gesture == "none"
    assert imgui.buttons == []
    assert imgui.size is None


def test_the_pointer_in_the_top_strip_shows_the_chip() -> None:
    gesture, imgui = _paint(_STRIP)
    assert gesture == "none"
    assert imgui.texts == []
    assert imgui.buttons == [_INFO, _DASH, _CROSS]


def test_pressing_the_cross_ends_the_frame() -> None:
    assert _paint(_STRIP, pressed=_CROSS)[0] == "ended"


def test_pressing_the_dash_docks_the_frame() -> None:
    assert _paint(_STRIP, pressed=_DASH)[0] == "minimized"


def test_a_frame_that_cannot_be_ended_has_no_cross() -> None:
    _, imgui = _paint(_STRIP, offers_end=False)
    assert imgui.buttons == [_INFO, _DASH]


def test_every_style_pushed_is_popped() -> None:
    _, imgui = _paint(_STRIP)
    assert imgui.pushed == imgui.popped == 10


def test_the_chip_sits_at_the_tiles_top_right_inside_its_border() -> None:
    _, imgui = _paint(_STRIP)
    assert imgui.pos is not None
    assert imgui.size is not None
    assert imgui.pos[0] + imgui.size[0] == 100.0 + 400.0 - 2.0
    assert imgui.pos[1] == 50.0 + 2.0


def test_pressing_the_info_button_asks_for_the_info_popup() -> None:
    assert _paint(_STRIP, pressed=_INFO)[0] == "info"


def test_the_chip_never_outgrows_a_narrow_tile() -> None:
    _, imgui = _paint((150.0, 60.0), tile_width=60.0)
    assert imgui.size is not None
    assert imgui.size[0] <= 60.0


def test_the_chip_is_a_button_and_its_bottom_rule_tall() -> None:
    _, imgui = _paint(_STRIP)
    assert imgui.size is not None
    assert imgui.size[1] == 22.0 + 1.0


def test_each_button_is_26_by_22() -> None:
    _, imgui = _paint(_STRIP)

    assert [(size.x, size.y) for size in imgui.button_sizes] == [(26.0, 22.0)] * 3


def test_a_window_over_the_strip_keeps_the_chip_hidden() -> None:
    _, imgui = _paint(_STRIP, hovered=_FLOATING)
    assert imgui.buttons == []
    assert imgui.size is None


def test_a_menu_popup_over_the_strip_keeps_the_chip_hidden() -> None:
    assert _paint(_STRIP, hovered=_MENU)[1].buttons == []


def test_nothing_hovered_keeps_the_chip_hidden() -> None:
    assert _paint(_STRIP, hovered=None)[1].buttons == []


def test_the_pointer_on_the_chip_itself_keeps_the_chip_shown() -> None:
    assert _paint(_STRIP, hovered=_CHIP)[1].buttons == [_INFO, _DASH, _CROSS]


def test_a_child_window_of_the_tile_under_the_pointer_shows_the_chip() -> None:
    assert _paint(_STRIP, hovered=_TILE_CHILD)[1].buttons == [_INFO, _DASH, _CROSS]


def test_releasing_the_button_on_the_chip_gives_focus_back_to_its_tile() -> None:
    _, imgui = _paint(_STRIP, hovered=_window("##frame_chip"), released=True)
    assert imgui.focused == [_TILE.name]


def test_the_chip_takes_no_focus_back_without_a_click_on_it() -> None:
    _, imgui = _paint(_STRIP, hovered=_TILE, released=True)
    assert imgui.focused == []


@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
def test_the_chips_two_lines_are_the_idle_border_grey(theme: LuxTheme) -> None:
    imgui = _Imgui(_STRIP)

    FrameChip(cast("Any", imgui), theme).paint(offers_end=True)

    assert imgui.rules == [theme.palette.border.as_tuple()] * 2
