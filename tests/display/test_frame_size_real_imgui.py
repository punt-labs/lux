"""A frame with no declared size opens at its content size, through real ImGui.

The check places a frame with ``WindowPlacement`` and runs real ImGui frames, so
the size read back is the one ImGui settled on, with no call stubbed.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from imgui_bundle import imgui

from punt_lux.display.content_fits import ContentFits
from punt_lux.display.free_window import FreeWindow
from punt_lux.display.replica.frame import Frame
from punt_lux.display.window_placement import WindowPlacement
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.geometry import Rect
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
    placement = WindowPlacement(
        placements={},
        free=FreeWindow(_MAX_SIZE, Rect(0.0, 0.0, 0.0, 0.0), ContentFits()),
        frames=(),
    )
    size = (0.0, 0.0)
    for _ in range(_FRAMES):
        imgui.new_frame()
        placement.place(frame, imgui, "f1")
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


def _size_after(
    frame: Frame,
    content: tuple[float, float],
    frames: int = _FRAMES,
    fits: ContentFits | None = None,
) -> tuple[float, float]:
    """Run ``frames`` real frames of ``content`` through the render loop's calls."""
    placement = WindowPlacement(
        placements={},
        free=FreeWindow(_MAX_SIZE, Rect(0.0, 0.0, 0.0, 0.0), fits or ContentFits()),
        frames=(),
    )
    size = (0.0, 0.0)
    for _ in range(frames):
        imgui.new_frame()
        placement.place(frame, imgui, "f1")
        imgui.begin("f1")
        placement.keep_fitted(frame, imgui)
        imgui.dummy(imgui.ImVec2(*content))
        win = imgui.get_window_size()
        size = (win.x, win.y)
        imgui.end()
        imgui.end_frame()
    return size


def test_frame_grows_when_its_content_grows(context: None) -> None:
    frame, fits = _frame(), ContentFits()
    _, before = _size_after(frame, (200.0, 100.0), fits=fits)

    _, after = _size_after(frame, (200.0, 300.0), fits=fits)

    assert after > before + 150.0


def test_frame_shrinks_when_its_content_shrinks(context: None) -> None:
    frame, fits = _frame(), ContentFits()
    _, before = _size_after(frame, (200.0, 300.0), fits=fits)

    _, after = _size_after(frame, (200.0, 100.0), fits=fits)

    assert after < before - 150.0


def test_frame_allows_for_the_scrollbar_once_capped(context: None) -> None:
    width, _ = _size_after(_frame(), (200.0, 3000.0), frames=8)
    style = imgui.get_style()

    assert width >= 200.0 + 2 * style.window_padding.x + style.scrollbar_size


def test_a_frame_with_a_declared_size_never_refits(context: None) -> None:
    frame = _frame(initial_size=(500, 400))

    assert _size_after(frame, (200.0, 800.0)) == (500.0, 400.0)


def _frames(
    frame: Frame,
    fits: ContentFits,
    content: tuple[float, float],
    count: int,
) -> tuple[float, float, float, float]:
    """Run ``count`` frames; return the window's ``(x, y, width, height)``."""
    placement = WindowPlacement(
        placements={},
        free=FreeWindow(_MAX_SIZE, Rect(0.0, 0.0, 0.0, 0.0), fits),
        frames=(),
    )
    rect = (0.0, 0.0, 0.0, 0.0)
    for _ in range(count):
        imgui.new_frame()
        placement.place(frame, imgui, "f1")
        imgui.begin("f1")
        placement.keep_fitted(frame, imgui)
        imgui.dummy(imgui.ImVec2(*content))
        pos, size = imgui.get_window_pos(), imgui.get_window_size()
        rect = (pos.x, pos.y, size.x, size.y)
        imgui.end()
        imgui.end_frame()
    return rect


def _drag_corner_grip(
    frame: Frame, fits: ContentFits, content: tuple[float, float], by: tuple[int, int]
) -> None:
    """Grab the bottom-right grip with the mouse and drag it ``by`` pixels."""
    io = imgui.get_io()
    x, y, width, height = _frames(frame, fits, content, 1)
    grip = (x + width - 3.0, y + height - 3.0)
    io.add_mouse_pos_event(*grip)
    _frames(frame, fits, content, 2)
    io.add_mouse_button_event(0, True)
    _frames(frame, fits, content, 2)
    for step in range(1, 5):
        io.add_mouse_pos_event(
            grip[0] + by[0] * step / 4.0, grip[1] + by[1] * step / 4.0
        )
        _frames(frame, fits, content, 1)
    io.add_mouse_button_event(0, False)
    _frames(frame, fits, content, 2)


def test_dragging_the_corner_grip_keeps_the_users_size(context: None) -> None:
    frame, fits = _frame(), ContentFits()
    _frames(frame, fits, (200.0, 100.0), 6)
    _drag_corner_grip(frame, fits, (200.0, 100.0), (150, 120))
    _, _, _, dragged = _frames(frame, fits, (200.0, 100.0), 2)

    # The content grows after the drag; a hand-sized frame must not snap to it.
    _, _, _, after = _frames(frame, fits, (200.0, 400.0), 6)

    assert after == dragged
