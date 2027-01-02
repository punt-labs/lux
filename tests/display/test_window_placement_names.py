"""WindowPlacement decides whether a tile's name is painted into its border."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import MagicMock, patch

import pytest
from imgui_bundle import imgui

from punt_lux.display.free_window import FreeWindow
from punt_lux.display.tiling.placement import Mode, Placement
from punt_lux.display.window_placement import TileTitles, WindowPlacement
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from tests.display.imgui_doubles import FloatBorderCalls

if TYPE_CHECKING:
    from punt_lux.display.content_fits import ContentFits
    from punt_lux.display.replica import Frame

_HUB = HubId.stub()
_KEY = HubScopedKey(_HUB, "f1")


class _DrawList:
    def __init__(self) -> None:
        self.texts: list[str] = []
        self.fills = 0
        self.rules = 0

    def push_clip_rect(self, *_args: object, **_kwargs: object) -> None:
        return None

    def pop_clip_rect(self) -> None:
        return None

    def add_rect_filled(self, *_args: object) -> None:
        self.fills += 1

    def add_text(self, _pos: object, _colour: int, text: str) -> None:
        self.texts.append(text)

    def add_line(self, *_args: object) -> None:
        self.rules += 1


def _vec2(x: float, y: float) -> Any:
    return SimpleNamespace(x=x, y=y)


class _Imgui(FloatBorderCalls):
    StyleVar_ = SimpleNamespace(item_spacing=SimpleNamespace(value=4))

    ImVec2 = staticmethod(_vec2)
    Col_ = SimpleNamespace(window_bg="window_bg")

    def __init__(self) -> None:
        self.draw = _DrawList()

    def dummy(self, _size: object) -> None:
        return None

    def get_window_draw_list(self) -> _DrawList:
        return self.draw

    def get_window_pos(self) -> Any:
        return SimpleNamespace(x=0.0, y=0.0)

    def get_frame_height(self) -> float:
        return 18.0

    def get_window_width(self) -> float:
        return 400.0

    def calc_text_size(self, text: str) -> Any:
        return SimpleNamespace(x=7.0 * len(text), y=14.0)

    def get_color_u32(self, _colour: object) -> int:
        return 1


class _NoFits:
    def is_outdated(self, frame: object) -> bool:
        """Say no font has changed."""
        return False

    def follow(self, frame: object, window: object, imgui: object) -> None:
        """Do nothing."""


def _frame() -> Frame:
    return cast(
        "Frame",
        SimpleNamespace(
            hub=_HUB,
            frame_id="f1",
            key=_KEY,
            hints=SimpleNamespace(flags={}),
            scenes={},
        ),
    )


def _placement(mode: Mode, *, shows_names: bool) -> WindowPlacement:
    return WindowPlacement.for_pass(
        free=FreeWindow.within(
            SimpleNamespace(x=2000.0, y=1000.0),
            Rect(0.0, 0.0, 0.0, 0.0),
            cast("ContentFits", _NoFits()),
        ),
        placements={_KEY: Placement(mode, Rect(0, 0, 400, 300))},
        frames=(),
        titles=TileTitles(visible=shows_names),
    )


def _painted(mode: Mode, *, shows_names: bool) -> _DrawList:
    imgui = _Imgui()
    _placement(mode, shows_names=shows_names).paint_name(
        _frame(), cast("Any", imgui), "Build log"
    )
    return imgui.draw


def test_a_tile_paints_its_name_while_names_are_shown() -> None:
    draw = _painted(Mode.TILED, shows_names=True)
    assert draw.texts == ["Build log"]
    assert draw.fills == 1


def test_a_tile_paints_no_name_and_leaves_its_border_whole_when_names_are_off() -> None:
    draw = _painted(Mode.TILED, shows_names=False)
    assert draw.texts == []
    assert draw.fills == 0


def test_a_floating_frame_paints_no_name_in_a_border() -> None:
    draw = _painted(Mode.FREE, shows_names=True)
    assert draw.texts == []


@pytest.mark.parametrize(("revealed", "quiet"), [({_KEY}, True), (set(), False)])
def test_a_float_a_room_switch_brought_back_does_not_take_focus(
    revealed: set[HubScopedKey], quiet: bool
) -> None:
    placement = WindowPlacement.for_pass(
        free=FreeWindow.within(
            imgui.ImVec2(2000.0, 1000.0),
            Rect(0.0, 0.0, 0.0, 0.0),
            cast("ContentFits", _NoFits()),
        ),
        placements={_KEY: Placement(Mode.FLOATING, Rect(0, 0, 400, 300))},
        frames=(),
        revealed=frozenset(revealed),
    )
    fake = MagicMock()
    fake.WindowFlags_ = imgui.WindowFlags_
    fake.Cond_ = imgui.Cond_
    fake.begin.return_value = (True, True)

    with patch("punt_lux.display.window_placement.FloatBorder"):
        placement.begin(_frame(), fake, "f1", p_open=True, flags=0)

    flags = fake.begin.call_args.args[2]
    assert bool(flags & imgui.WindowFlags_.no_focus_on_appearing.value) is quiet
