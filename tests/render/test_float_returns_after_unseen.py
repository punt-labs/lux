"""A floating frame comes back after ImGui has compacted its unseen window.

ImGui frees part of a window's memory once the window has gone unseen for
``config_memory_compact_timer`` seconds, and gives it back when it next begins.
Lux reads the window before that, to say where it goes.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from imgui_bundle import imgui

from punt_lux.display.content_fits import ContentFits
from punt_lux.display.replica.frame import Frame
from punt_lux.display.tiling.placement import Mode, Placement
from punt_lux.display.window_placement import WindowPlacement
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId

_AREA = Rect(0.0, 19.0, 1200.0, 751.0)


@pytest.fixture(autouse=True)
def _display() -> Iterator[None]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(1200.0, 800.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    yield
    imgui.destroy_context()


def _paint(frame: Frame, fits: ContentFits, mode: Mode, count: int = 8) -> Rect:
    key = HubScopedKey(frame.hub, frame.frame_id)
    seen = Rect(0.0, 0.0, 0.0, 0.0)
    for _ in range(count):
        imgui.new_frame()
        placement = WindowPlacement.for_pass(
            imgui.ImVec2(1200.0, 781.0),
            placements={key: Placement(mode, Rect(0.0, 0.0, 0.0, 0.0))},
            frames=(),
            fits=fits,
            work_area=_AREA,
        )
        placement.place(frame, imgui, frame.frame_id)
        imgui.begin(frame.frame_id)
        placement.keep_fitted(frame, imgui)
        imgui.dummy(imgui.ImVec2(300.0, 100.0))
        at, size = imgui.get_window_pos(), imgui.get_window_size()
        seen = Rect(at.x, at.y, size.x, size.y)
        imgui.end()
        imgui.end_frame()
    return seen


def _leave_unseen(seconds: float) -> None:
    """Run passes without the frame for ``seconds`` of ImGui's own clock."""
    io = imgui.get_io()
    usual = io.delta_time
    for _ in range(4):
        io.delta_time = seconds / 4
        imgui.new_frame()
        imgui.end_frame()
    io.delta_time = usual


@pytest.mark.parametrize("mode", [Mode.FREE, Mode.FLOATING])
def test_a_window_unseen_for_over_a_minute_comes_back_where_it_was(mode: Mode) -> None:
    frame = Frame(
        hub=HubId.stub(),
        frame_id="f0",
        title="F",
        owner_fds=set(),
        scenes={},
        scene_order=[],
        cascade_index=0,
        generation=FrameGeneration.never_shown(),
    )
    fits = ContentFits()
    left = _paint(frame, fits, mode)

    _leave_unseen(imgui.get_io().config_memory_compact_timer + 5.0)
    window = imgui.internal.find_window_by_name(frame.frame_id)
    assert window is not None and window.memory_compacted

    assert _paint(frame, fits, mode) == left
