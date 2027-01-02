"""Content scrolled up in a tile stays clear of the name in its top border."""

from __future__ import annotations

import ctypes
from typing import TYPE_CHECKING, Any, Literal, Self, cast, final

import numpy as np
import pytest
from imgui_bundle import ImVec2, imgui

from punt_lux.display.content_fits import ContentFits
from punt_lux.display.frame_painter import FramePainter
from punt_lux.display.free_window import FreeWindow
from punt_lux.display.replica.frame import Frame
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.tiling.placement import Mode, Placement
from punt_lux.display.window_placement import WindowPlacement
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId

if TYPE_CHECKING:
    from collections.abc import Iterator

type _Kind = Literal["rows", "child"]

_RED = 0xFF0000FF  # packed 0xAABBGGRR
_ROW = "module_138.py"
_SCROLL = 30.0


@final
class _Window:
    """Stand in for the painter's other collaborators, drawing one red body."""

    _kind: _Kind
    _scroll: float

    def __new__(cls, kind: _Kind, scroll: float) -> Self:
        self = super().__new__(cls)
        self._kind, self._scroll = kind, scroll
        return self

    def frame_window_label(self, _frame: Frame) -> str:
        return "files##f1"

    def frame_title(self, _frame: Frame) -> str:
        return "files"

    def painted(self, *_args: object, **_kwargs: object) -> None:
        pass

    def record_frame(self, _frame_id: str) -> None:
        pass

    def render(self, *_args: object) -> None:
        imgui.set_scroll_y(self._scroll)
        imgui.push_style_color(imgui.Col_.text.value, _RED)
        if self._kind == "child":
            # A log and a table scroll in a child window with its own draw list.
            imgui.begin_child("log", ImVec2(0.0, 120.0))
            self._rows(20)
            imgui.end_child()
        self._rows(100)
        imgui.pop_style_color()

    @staticmethod
    def _rows(count: int) -> None:
        for _ in range(count):
            imgui.text(_ROW)


@pytest.fixture
def context() -> Iterator[None]:
    created = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename("")
    io.display_size = ImVec2(800, 600)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    yield
    imgui.destroy_context(created)


def _highest_red_pixel() -> float:
    """Return the top of the body's text as the GPU would show it, clips applied."""
    stride = imgui.VERTEX_SIZE // 4
    tops: list[float] = []
    for draw in imgui.get_draw_data().cmd_lists:
        count = draw.vtx_buffer.size()
        if not count:
            continue
        address = draw.vtx_buffer.data_address()
        words = np.ctypeslib.as_array(
            (ctypes.c_uint32 * (count * stride)).from_address(address)
        ).reshape(count, stride)
        floats = words.view(np.float32)
        indices = (ctypes.c_uint32 * draw.idx_buffer.size()).from_address(
            draw.idx_buffer.data_address()
        )
        for command in draw.cmd_buffer:
            first = command.idx_offset
            for index in indices[first : first + command.elem_count]:
                at = command.vtx_offset + index
                if words[at][stride - 1] == _RED:
                    tops.append(max(float(floats[at][1]), command.clip_rect.y))
    return min(tops)


def _paint(kind: _Kind, scroll: float) -> float:
    """Paint a scrolled tile through the painter; return its body's highest pixel."""
    frame = Frame(
        hub=HubId.stub(),
        frame_id="f1",
        title="files",
        owner_fds=set(),
        scenes={},
        scene_order=[],
        generation=FrameGeneration.never_shown(),
    )
    placement = WindowPlacement(
        placements={
            HubScopedKey(frame.hub, "f1"): Placement(Mode.TILED, Rect(0, 0, 400, 300))
        },
        free=FreeWindow((800.0, 600.0), Rect(0.0, 0.0, 0.0, 0.0), ContentFits()),
        frames=(),
        theme=LuxTheme.dark(),
    )
    doubles = cast("Any", _Window(kind, scroll))
    painter = FramePainter(
        addressing=doubles,
        tiles=doubles,
        body=doubles,
        info=doubles,
        geometry=doubles,
    )
    for _ in range(3):  # a scroll takes effect on the frame after it is asked for
        imgui.get_io().delta_time = 1 / 60
        imgui.new_frame()
        painter.paint(frame, imgui, placement)
        imgui.render()
    return _highest_red_pixel()


def _name_bottom() -> float:
    """Return how far down the name's letters and their tails reach."""
    line = LuxTheme.dark().TILE_BORDER
    return line / 2.0 + imgui.get_font_size() / 2.0 + 2.0


@pytest.mark.parametrize("kind", ["rows", "child"])
def test_scrolled_content_stays_clear_of_the_name(context: None, kind: _Kind) -> None:
    highest = _paint(kind, _SCROLL)

    assert highest >= _name_bottom()


def test_unscrolled_content_starts_where_it_did(context: None) -> None:
    unscrolled = _paint("rows", 0.0)

    # The content's top, 10 down, plus at most the space above a letter.
    assert 10.0 <= unscrolled < 10.0 + imgui.get_font_size() / 2.0
