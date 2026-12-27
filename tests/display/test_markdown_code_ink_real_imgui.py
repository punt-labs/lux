"""A code block's plain text is the palette's text colour, inside a hairline."""

from __future__ import annotations

from typing import TYPE_CHECKING

import imgui_bundle
import pytest
from imgui_bundle import imgui

from punt_lux.display.markdown_code_ink import CodeInk
from punt_lux.display.terminal.legible_text import LegibleText
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.theme.palette import Rgba
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator

_RGB = 0x00FFFFFF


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


def _colours(name_part: str) -> set[int]:
    """Return the colours drawn by the windows whose name holds ``name_part``."""
    found: set[int] = set()
    context = imgui.get_current_context()
    assert context is not None
    for window in context.windows:
        if name_part in window.name and "copy_overlay" not in window.name:
            vertices = window.draw_list.vtx_buffer
            found |= {vertices[i].col & _RGB for i in range(vertices.size())}
    return found


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_code_reads_in_the_text_colour_inside_a_hairline(
    display: RealImguiPopups, theme: str
) -> None:
    palette = LuxTheme.named(theme).palette
    display.wear(theme)
    content = "```sh\nuv build\n```\n"

    display.show_wire("fa", {"kind": "markdown", "id": "md", "content": content})
    display.frames(4)

    painted = _colours("fa#")
    assert _rgb(palette.text) in painted
    assert _rgb(palette.border) in painted


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_a_code_block_sits_on_the_palettes_code_colour(
    display: RealImguiPopups, theme: str
) -> None:
    palette = LuxTheme.named(theme).palette
    mockup = {"dark": 0x0D0D0D, "light": 0xF0F0F0}
    display.wear(theme)

    display.show_wire(
        "fa", {"kind": "markdown", "id": "md", "content": "```sh\nuv build\n```\n"}
    )
    display.frames(4)

    assert _ground_of_the_code_block(palette.border) == _rgb(Rgba.of(mockup[theme]))


def _ground_of_the_code_block(edge: Rgba) -> int:
    """Return the colour painted last, under the text, across the code block."""
    context = imgui.get_current_context()
    assert context is not None
    block = next(
        w
        for w in context.windows
        if "fa#" in w.name and "/" in w.name and "copy_overlay" not in w.name
    )
    under = block.parent_window.draw_list.vtx_buffer
    corner = block.inner_rect.min
    here = [
        under[n].col & _RGB
        for n in range(under.size())
        if (under[n].pos.x, under[n].pos.y) == (corner.x, corner.y)
        and under[n].col & _RGB != _rgb(edge)  # the hairline around it
    ]
    return here[-1]


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_a_ticked_task_shows_its_tick_on_the_page(
    display: RealImguiPopups, theme: str
) -> None:
    # The page under a task list is the frame, so a tick in the colour drawn on
    # ink would not show at all.
    palette = LuxTheme.named(theme).palette
    display.wear(theme)
    painted: dict[str, list[int]] = {}

    for mark in (" ", "x"):
        content = f"- [{mark}] done\n"
        display.show_wire("fa", {"kind": "markdown", "id": "md", "content": content})
        display.frames(4)
        painted[mark] = _vertex_colours("fa")

    ink, on_ink = _rgb(palette.ink), _rgb(palette.on_ink)
    assert painted["x"].count(on_ink) == painted[" "].count(on_ink)
    assert painted["x"].count(ink) > painted[" "].count(ink)


def _vertex_colours(name_part: str) -> list[int]:
    """Return the colour of every vertex of the windows holding ``name_part``."""
    context = imgui.get_current_context()
    assert context is not None
    return [
        window.draw_list.vtx_buffer[i].col & _RGB
        for window in context.windows
        if name_part in window.name
        for i in range(window.draw_list.vtx_buffer.size())
    ]


_SYNTAX = (
    "keyword",
    "declaration",
    "number",
    "string",
    "punctuation",
    "preprocessor",
    "identifier",
    "qualified_separator",
    "comment",
)


def _library(theme: str) -> imgui_bundle.imgui_color_text_edit.TextEditor.Palette:
    """Return the editor palette rich_md draws code with in ``theme``."""
    if theme == "dark":
        return imgui_bundle.imgui_color_text_edit.TextEditor.get_dark_palette()
    return imgui_bundle.imgui_color_text_edit.TextEditor.get_light_palette()


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_every_syntax_colour_reads_on_the_code_colour(theme: str) -> None:
    palette = LuxTheme.named(theme).palette
    inks = CodeInk(imgui, imgui_bundle.imgui_color_text_edit.TextEditor).syntax_inks(
        palette
    )
    faint: dict[str, float] = {}

    for name in _SYNTAX:
        drawn = _library(theme).get(
            getattr(imgui_bundle.imgui_color_text_edit.TextEditor.Color, name)
        )
        red, green, blue, _ = inks[drawn].to_bytes(4, "little")
        contrast = LegibleText((red, green, blue), palette.code.bytes).contrast()
        if contrast < 4.5:
            faint[name] = contrast

    assert faint == {}


_SCRIPT = "```python\n# wheels to build\nwheels = 3\nretries = 41\n```\n"


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_a_code_block_has_one_flat_ground(display: RealImguiPopups, theme: str) -> None:
    display.wear(theme)
    display.show_wire("fa", {"kind": "markdown", "id": "md", "content": _SCRIPT})
    display.frames(4)

    assert _washes("fa#", _library(theme)) == []


def test_light_numbers_and_comments_are_darkened(display: RealImguiPopups) -> None:
    display.wear("light")
    display.show_wire("fa", {"kind": "markdown", "id": "md", "content": _SCRIPT})
    display.frames(4)
    library = imgui_bundle.imgui_color_text_edit.TextEditor.get_light_palette()
    faint = {
        library.get(imgui_bundle.imgui_color_text_edit.TextEditor.Color.number) & _RGB,
        library.get(imgui_bundle.imgui_color_text_edit.TextEditor.Color.comment) & _RGB,
    }

    assert _colours("fa#") & faint == set()


def _washes(
    name_part: str, library: imgui_bundle.imgui_color_text_edit.TextEditor.Palette
) -> list[int]:
    """Return the current-line highlight colours still showing in the code block."""
    washes = {
        library.get(
            imgui_bundle.imgui_color_text_edit.TextEditor.Color.current_line_highlight
        ),
        library.get(
            imgui_bundle.imgui_color_text_edit.TextEditor.Color.current_line_highlight_border
        ),
    }
    context = imgui.get_current_context()
    assert context is not None
    return [
        window.draw_list.vtx_buffer[i].col
        for window in context.windows
        if name_part in window.name
        for i in range(window.draw_list.vtx_buffer.size())
        if window.draw_list.vtx_buffer[i].col in washes
    ]
