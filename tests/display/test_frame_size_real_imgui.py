"""A frame with no declared size opens at its content size, through real ImGui.

The check places a frame with ``FramePlacement`` and runs real ImGui frames, so
the size read back is the one ImGui settled on, with no call stubbed.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from imgui_bundle import imgui

from punt_lux.display.frame_placement import FramePlacement
from punt_lux.display.replica.frame import Frame
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.identity import HubId

_MAX_SIZE = (800.0, 600.0)
_FRAMES = 4


@pytest.fixture
def context() -> Iterator[None]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(1200.0, 800.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    yield
    imgui.destroy_context()


def _frame(initial_size: tuple[int, int] | None = None) -> Frame:
    return Frame(
        hub=HubId.stub(),
        frame_id="f1",
        title="F",
        owner_fds=set(),
        scenes={},
        scene_order=[],
        initial_size=initial_size,
        generation=FrameGeneration.never_shown(),
    )


def _settled_size(frame: Frame, content: tuple[float, float]) -> tuple[float, float]:
    """Place ``frame``, fill it with a ``content``-sized dummy, return its size."""
    placement = FramePlacement(fitting=False, tile_layout={}, max_size=_MAX_SIZE)
    size = (0.0, 0.0)
    for _ in range(_FRAMES):
        imgui.new_frame()
        placement.place(frame, imgui)
        imgui.begin("f1")
        imgui.dummy(imgui.ImVec2(*content))
        win = imgui.get_window_size()
        size = (win.x, win.y)
        imgui.end()
        imgui.end_frame()
    return size


def test_frame_without_size_opens_at_its_content_size(context: None) -> None:
    width, height = _settled_size(_frame(), (200.0, 100.0))
    assert width < 300.0
    assert height < 200.0


def test_frame_without_size_is_capped_at_max_size(context: None) -> None:
    size = _settled_size(_frame(), (3000.0, 3000.0))
    assert size == _MAX_SIZE


def test_frame_with_declared_size_keeps_it(context: None) -> None:
    size = _settled_size(_frame(initial_size=(500, 400)), (200.0, 100.0))
    assert size == (500.0, 400.0)
