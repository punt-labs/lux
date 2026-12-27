"""LoadedFace -- lending its four fonts, and giving them back to the atlas."""

from __future__ import annotations

from typing import TYPE_CHECKING

import imgui_bundle
import pytest
from imgui_bundle import imgui

from punt_lux.display.interface_face import InterfaceFace
from punt_lux.display.loaded_face import LoadedFace

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture
def face() -> Iterator[LoadedFace]:
    context = imgui.create_context()
    imgui.get_io().set_ini_filename("")
    files = InterfaceFace.named("inter").files
    atlas = imgui.get_io().fonts
    styles = (files.regular, files.bold, files.italic, files.bold_italic)
    yield LoadedFace(
        *(atlas.add_font_from_file_ttf(str(style.path), 13.0) for style in styles)
    )
    imgui.destroy_context(context)


def test_markdown_is_lent_each_style_as_itself(face: LoadedFace) -> None:
    options = imgui_bundle.rich_md.MarkdownFontOptions()

    face.lend_to(options)

    assert (
        options.regular_font,
        options.bold_font,
        options.italic_font,
        options.bold_italic_font,
    ) == (face.regular, face.bold, face.italic, face.bold_italic)


def test_releasing_takes_all_four_and_no_other_font(face: LoadedFace) -> None:
    atlas = imgui.get_io().fonts
    other = atlas.add_font_default_vector()

    face.release()

    assert list(atlas.fonts) == [other]
