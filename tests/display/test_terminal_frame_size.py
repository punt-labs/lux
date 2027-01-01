"""A new terminal frame opens at 132 columns by 40 rows."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Literal

import pytest
from imgui_bundle import imgui

from punt_lux.display.content_fits import ContentFits
from punt_lux.display.frame_presentation import FramePresentation
from punt_lux.display.free_window import FreeWindow
from punt_lux.display.replica.frame import Frame
from punt_lux.display.terminal.frame_size import TerminalFrameSize
from punt_lux.display.terminal.painter import CellGrid
from punt_lux.display.theme.float_border import FloatBorder
from punt_lux.display.theme.scale import Scale
from punt_lux.display.tiling.placement import Mode, Placement
from punt_lux.display.window_placement import WindowPlacement
from punt_lux.wire.model import GroupElement, SceneMessage, TextElement
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId

_MAX_SIZE = (800.0, 600.0)


@pytest.fixture
def context() -> Iterator[None]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(2000.0, 1400.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    imgui.new_frame()
    yield
    imgui.end_frame()
    imgui.destroy_context()


def _scene(*elements: TextElement | TerminalElement) -> SceneMessage:
    return SceneMessage(id="s1", elements=list(elements), frame_id="f1")


def _frame(scene: SceneMessage, initial_size: tuple[int, int] | None = None) -> Frame:
    return Frame(
        hub=HubId.stub(),
        frame_id="f1",
        title="F",
        owner_fds=set(),
        scenes={"s1": scene},
        scene_order=["s1"],
        initial_size=initial_size,
        generation=FrameGeneration.never_shown(),
    )


def _terminal_frame(initial_size: tuple[int, int] | None = None) -> Frame:
    return _frame(_scene(TerminalElement(id="t", session="s")), initial_size)


def test_size_is_132_columns_by_40_rows_plus_the_frame_chrome(context: None) -> None:
    grid = CellGrid.for_current_font(imgui.ImVec2(0.0, 0.0))
    pad_x, pad_y = FloatBorder.content_pad()

    width, height = TerminalFrameSize.measure(imgui)

    assert width == pytest.approx(132 * grid.cell_w + 2 * pad_x)
    assert height == pytest.approx(
        40 * grid.cell_h + FloatBorder.title_band() + 2 * pad_y
    )


def test_a_terminal_frame_without_a_declared_size_opens_at_that_size(
    context: None,
) -> None:
    assert FramePresentation.initial_size(
        _terminal_frame(), imgui
    ) == TerminalFrameSize.measure(imgui)


def test_a_terminal_frame_with_a_declared_size_keeps_it(context: None) -> None:
    frame = _terminal_frame(initial_size=(700, 500))

    assert FramePresentation.initial_size(frame, imgui) == (700.0, 500.0)


def test_a_frame_without_a_terminal_still_fits_its_content(context: None) -> None:
    frame = _frame(_scene(TextElement(id="t", content="hi")))

    assert FramePresentation.initial_size(frame, imgui) == (0.0, 0.0)
    assert FramePresentation.is_content_fit(frame)


def test_a_terminal_frame_is_not_content_fit(context: None) -> None:
    assert not FramePresentation.is_content_fit(_terminal_frame())


def test_a_terminal_nested_in_a_group_still_counts(context: None) -> None:
    group = GroupElement(id="g", children=[TerminalElement(id="t", session="s")])
    frame = _frame(SceneMessage(id="s1", elements=[group], frame_id="f1"))

    assert not FramePresentation.is_content_fit(frame)


def _settled_size(
    frame: Frame, grid: tuple[float, float], frames: int
) -> tuple[float, float]:
    """Run real frames in which the terminal's grid fills ``grid`` (cols x rows)."""
    placement = WindowPlacement(
        placements={},
        free=FreeWindow(_MAX_SIZE, Rect(0.0, 0.0, 0.0, 0.0), ContentFits()),
        frames=(),
    )
    size = (0.0, 0.0)
    for _ in range(frames):
        imgui.end_frame()
        imgui.new_frame()
        placement.place(frame, imgui, "f1")
        imgui.begin("f1")
        placement.keep_fitted(frame, imgui)
        imgui.dummy(imgui.ImVec2(*grid))
        win = imgui.get_window_size()
        size = (win.x, win.y)
        imgui.end()
    return size


def test_a_terminal_frame_opens_at_132_by_40_through_real_imgui(
    context: None,
) -> None:
    expected = TerminalFrameSize.measure(imgui)

    assert _settled_size(_terminal_frame(), (300.0, 200.0), 6) == expected


@pytest.fixture(params=[1.0, 1.25])
def scaled(request: pytest.FixtureRequest) -> Iterator[None]:
    """A context whose desktop scale is set before its first frame."""
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(2000.0, 1400.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    style = imgui.get_style()
    style.font_scale_dpi = request.param
    Scale.follow(style)
    imgui.new_frame()
    yield
    imgui.end_frame()
    style.font_scale_dpi = 1.0
    Scale.follow(style)
    imgui.destroy_context()


def test_a_floating_terminal_has_room_for_132_by_40_inside_its_border(
    scaled: None,
) -> None:
    frame = _terminal_frame()
    placement = WindowPlacement(
        placements={},
        free=FreeWindow((2000.0, 1400.0), Rect(0.0, 0.0, 0.0, 0.0), ContentFits()),
        frames=(),
    )
    room, cell = imgui.ImVec2(0.0, 0.0), (0.0, 0.0)
    for _ in range(4):
        imgui.end_frame()
        imgui.new_frame()
        placement.begin(frame, imgui, "f1", p_open=True, flags=0)
        placement.keep_fitted(frame, imgui)
        room = imgui.get_content_region_avail()
        grid = CellGrid.for_current_font(imgui.ImVec2(0.0, 0.0))
        cell = (grid.cell_w, grid.cell_h)
        imgui.end()

    assert (room.x // cell[0], room.y // cell[1]) == (132.0, 40.0)


def test_a_terminal_frame_does_not_chase_its_grid(context: None) -> None:
    frame = _terminal_frame()
    opened = _settled_size(frame, (300.0, 200.0), 6)

    # The terminal re-fits its grid to the window, so its content height moves.
    assert _settled_size(frame, (300.0, 500.0), 6) == opened


def _tabbed_frame(layout: Literal["tab", "stack"]) -> Frame:
    scenes = {
        "s1": SceneMessage(
            id="s1", elements=[TerminalElement(id="t", session="s")], frame_id="f1"
        ),
        "s2": SceneMessage(
            id="s2", elements=[TextElement(id="x", content="hi")], frame_id="f1"
        ),
    }
    return Frame(
        hub=HubId.stub(),
        frame_id="f1",
        title="F",
        owner_fds=set(),
        scenes=scenes,
        scene_order=["s1", "s2"],
        layout=layout,
        generation=FrameGeneration.never_shown(),
    )


def test_a_frame_with_tabs_adds_the_tab_bar_height(context: None) -> None:
    plain = FramePresentation.initial_size(_terminal_frame(), imgui)
    tabbed = FramePresentation.initial_size(_tabbed_frame("tab"), imgui)

    assert tabbed[1] - plain[1] == pytest.approx(
        imgui.get_frame_height() + imgui.get_style().item_spacing.y
    )


def test_a_stacked_frame_adds_no_tab_bar_height(context: None) -> None:
    assert FramePresentation.initial_size(
        _tabbed_frame("stack"), imgui
    ) == FramePresentation.initial_size(_terminal_frame(), imgui)


def test_a_terminal_tile_floated_by_the_toggle_opens_at_132_by_40(
    context: None,
) -> None:
    """A terminal has no content size, so a toggled float keeps its 132 by 40."""
    frame = _terminal_frame()
    placement = WindowPlacement(
        placements={
            HubScopedKey(frame.hub, frame.frame_id): Placement(
                Mode.FREE_AGAIN, Rect(0.0, 0.0, 0.0, 0.0)
            )
        },
        free=FreeWindow(_MAX_SIZE, Rect(0.0, 0.0, 0.0, 0.0), ContentFits()),
        frames=(),
    )
    size = (0.0, 0.0)
    for _ in range(4):
        imgui.end_frame()
        imgui.new_frame()
        placement.place(frame, imgui, "f1")
        imgui.begin("f1")
        placement.keep_fitted(frame, imgui)
        imgui.dummy(imgui.ImVec2(300.0, 200.0))
        win = imgui.get_window_size()
        size = (win.x, win.y)
        imgui.end()
    grid = CellGrid.for_current_font(imgui.ImVec2(0.0, 0.0))
    assert size == TerminalFrameSize.measure(imgui)
    assert size[0] >= 80 * grid.cell_w
    assert size[1] >= 24 * grid.cell_h
