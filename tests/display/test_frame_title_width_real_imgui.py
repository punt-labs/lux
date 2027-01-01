"""A frame with narrow content still shows its whole title, through real ImGui.

The info disc sits left of the close button. A title wider than the content must
widen the frame, so the title text ends before the disc begins.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from imgui_bundle import imgui

from punt_lux.display.content_fits import ContentFits
from punt_lux.display.free_window import FreeWindow
from punt_lux.display.replica.frame import Frame
from punt_lux.display.title_bar_slots import TitleBarSlots
from punt_lux.display.window_placement import WindowPlacement
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.identity import HubId

_MAX_SIZE = (800.0, 600.0)
_FRAMES = 6
_TITLE = "Release checklist"
_LONG_TITLE = "Release checklist for the quarterly platform migration " * 8


@pytest.fixture
def context() -> Iterator[None]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(1200.0, 800.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    yield
    imgui.destroy_context()


def _frame() -> Frame:
    return Frame(
        hub=HubId.stub(),
        frame_id="f1",
        title=_TITLE,
        owner_fds=set(),
        scenes={},
        scene_order=[],
        generation=FrameGeneration.never_shown(),
    )


def _settled_width(title: str, content: tuple[float, float], align: float) -> float:
    """Run real frames of a content-fit frame titled ``title``; return its width.

    ``align`` is the style's horizontal title alignment: 0 left, 0.5 centered.
    """
    imgui.get_style().window_title_align = imgui.ImVec2(align, 0.5)
    frame = _frame()
    placement = WindowPlacement(
        placements={},
        free=FreeWindow(_MAX_SIZE, Rect(0.0, 0.0, 0.0, 0.0), ContentFits()),
        frames=(),
    )
    width = 0.0
    for _ in range(_FRAMES):
        imgui.new_frame()
        placement.place(frame, imgui, f"{title}##f1")
        imgui.begin(f"{title}##f1", True)
        placement.keep_fitted(frame, imgui)
        imgui.dummy(imgui.ImVec2(*content))
        width = imgui.get_window_size().x
        imgui.end()
        imgui.end_frame()
    return width


def _gap_between_title_and_disc(title: str, width: float, align: float) -> float:
    """Return the pixels between the title text's right edge and the disc's left."""
    style = imgui.get_style()
    text = imgui.calc_text_size(title).x
    button = imgui.get_font_size() + style.item_inner_spacing.x
    left = style.frame_padding.x
    right = style.frame_padding.x + button
    title_end = left + align * (width - left - right - text) + text
    disc_start = width - TitleBarSlots().reserved_width(imgui.get_frame_height())
    return disc_start - title_end


_ALIGNS = pytest.mark.parametrize("align", [0.0, 0.5])


@_ALIGNS
def test_narrow_content_does_not_squeeze_the_title_under_the_disc(
    context: None, align: float
) -> None:
    width = _settled_width(_TITLE, (60.0, 20.0), align)

    assert _gap_between_title_and_disc(_TITLE, width, align) >= 0.0


@_ALIGNS
def test_a_frame_whose_content_is_wider_than_its_title_keeps_the_content_width(
    context: None, align: float
) -> None:
    width = _settled_width(_TITLE, (500.0, 20.0), align)

    assert width >= 500.0
    assert _gap_between_title_and_disc(_TITLE, width, align) >= 0.0


@_ALIGNS
def test_a_title_wider_than_the_cap_is_clipped_not_overgrown(
    context: None, align: float
) -> None:
    width = _settled_width(_LONG_TITLE, (60.0, 20.0), align)

    assert width == _MAX_SIZE[0]
