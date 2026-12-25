"""VertexInk repaints a real draw list's colours and keeps each vertex's alpha."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from punt_lux.display.vertex_ink import VertexInk

if TYPE_CHECKING:
    from collections.abc import Iterator

# Packed colours are 0xAABBGGRR.
_RED = 0xFF0000FF
_GREEN = 0xFF00FF00
_BLUE = 0xFFFF0000
_GREY = 0xFF808080
_HALF_RED = 0x800000FF
_RED_WASH = 0x280000FF


@pytest.fixture
def draw() -> Iterator[imgui.ImDrawList]:
    """Yield the foreground draw list of a headless frame."""
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(400.0, 300.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    io.delta_time = 1 / 60
    imgui.new_frame()
    yield imgui.get_foreground_draw_list()
    imgui.render()
    imgui.destroy_context()


def _colours(draw: imgui.ImDrawList) -> list[int]:
    vertices = draw.vtx_buffer
    return [vertices[i].col for i in range(vertices.size())]


def _rect(draw: imgui.ImDrawList, colour: int) -> slice:
    """Draw a filled box and return where its vertices are."""
    start = draw.vtx_buffer.size()
    draw.add_rect_filled(imgui.ImVec2(10, 10), imgui.ImVec2(50, 50), colour)
    return slice(start, draw.vtx_buffer.size())


def _inked(colour: int, ink: int) -> int:
    """Return ``colour``'s alpha over ``ink``'s colour."""
    return (colour & 0xFF000000) | (ink & 0x00FFFFFF)


def test_repaint_changes_the_colour_and_keeps_each_alpha(
    draw: imgui.ImDrawList,
) -> None:
    solid, half = _rect(draw, _RED), _rect(draw, _HALF_RED)
    before = _colours(draw)

    VertexInk(imgui, {_RED: _GREEN}).repaint(draw, 0)

    after = _colours(draw)
    assert after[solid] == [_inked(c, _GREEN) for c in before[solid]]
    assert after[half] == [_inked(c, _GREEN) for c in before[half]]
    assert _GREEN in after[solid]
    assert 0x8000FF00 in after[half]


def test_earlier_vertices_and_unmapped_colours_are_left_alone(
    draw: imgui.ImDrawList,
) -> None:
    earlier, later, other = _rect(draw, _RED), _rect(draw, _RED), _rect(draw, _GREY)
    before = _colours(draw)

    VertexInk(imgui, {_RED: _GREEN}).repaint(draw, later.start)

    after = _colours(draw)
    assert after[earlier] == before[earlier]
    assert after[other] == before[other]
    assert _GREEN in after[later]
    assert _RED not in after[later]


def test_a_map_that_swaps_two_colours_swaps_them(draw: imgui.ImDrawList) -> None:
    red, blue = _rect(draw, _RED), _rect(draw, _BLUE)
    before = _colours(draw)

    VertexInk(imgui, {_RED: _BLUE, _BLUE: _RED}).repaint(draw, 0)

    after = _colours(draw)
    assert after[red] == [_inked(c, _BLUE) for c in before[red]]
    assert after[blue] == [_inked(c, _RED) for c in before[blue]]


def test_erase_clears_a_faint_wash_and_leaves_solid_text(
    draw: imgui.ImDrawList,
) -> None:
    wash = _rect(draw, _RED_WASH)
    start = draw.vtx_buffer.size()
    draw.add_text(imgui.ImVec2(10, 10), _RED, "Build")
    text = slice(start, draw.vtx_buffer.size())
    before = _colours(draw)
    assert _RED_WASH in before[wash]
    assert _RED in before[text]

    VertexInk(imgui, {}).erase(draw, [_RED_WASH])

    after = _colours(draw)
    assert [c >> 24 for c in after[wash]] == [0] * len(before[wash])
    assert after[text] == before[text]


def test_an_unknown_vertex_layout_is_left_unchanged(draw: imgui.ImDrawList) -> None:
    _rect(draw, _RED)
    _rect(draw, _RED_WASH)
    before = _colours(draw)
    ink = VertexInk(SimpleNamespace(VERTEX_SIZE=24), {_RED: _GREEN})

    ink.repaint(draw, 0)
    ink.erase(draw, [_RED_WASH])

    assert _colours(draw) == before
