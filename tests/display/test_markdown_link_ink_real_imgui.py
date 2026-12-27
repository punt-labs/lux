"""Markdown links are painted in the palette's link colour, body text is not."""

from __future__ import annotations

from typing import TYPE_CHECKING

import imgui_bundle
import pytest
from imgui_bundle import imgui

from punt_lux.display.theme.lux_theme import LuxTheme
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.display.theme.palette import Rgba

_RGB = 0x00FFFFFF
_LINK = "[run log](https://example.com/run)"


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    popups = RealImguiPopups(monkeypatch)
    imgui_bundle.rich_md.initialize_markdown(imgui_bundle.rich_md.MarkdownOptions())
    imgui_bundle.rich_md.get_font_loader_function()()
    yield popups
    imgui_bundle.rich_md.de_initialize_markdown()
    popups.destroy()


def _rgb(colour: Rgba) -> int:
    return imgui.color_convert_float4_to_u32(imgui.ImVec4(*colour.as_tuple())) & _RGB


def _painted(display: RealImguiPopups, theme: str, content: str) -> set[int]:
    """Return the colours of the vertices a markdown frame draws in ``theme``."""
    display.wear(theme)
    display.show_wire("fa", {"kind": "markdown", "id": "md", "content": content})
    display.frames(4)
    vertices = display.frame_window("fa").draw_list.vtx_buffer
    return {vertices[index].col & _RGB for index in range(vertices.size())}


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_a_link_is_painted_in_the_palettes_link_colour(
    display: RealImguiPopups, theme: str
) -> None:
    palette = LuxTheme.named(theme).palette

    painted = _painted(display, theme, f"See the {_LINK}.")

    assert _rgb(palette.link) in painted
    assert _rgb(palette.text) in painted


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_body_text_without_a_link_is_left_alone(
    display: RealImguiPopups, theme: str
) -> None:
    palette = LuxTheme.named(theme).palette

    painted = _painted(display, theme, "See the run log.")

    assert _rgb(palette.link) not in painted
    assert _rgb(palette.text) in painted


def test_nothing_is_written_when_the_vertex_size_differs(
    display: RealImguiPopups, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(imgui, "VERTEX_SIZE", 24)

    painted = _painted(display, "dark", f"See the {_LINK}.")

    assert _rgb(LuxTheme.dark().palette.link) not in painted
