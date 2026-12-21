"""Markdown body text is painted at the size the other text elements use."""

from __future__ import annotations

from punt_lux.display.fonts import FontLoader
from punt_lux.display.markdown_links import MarkdownLinks
from punt_lux.display.setup import DisplaySetup


def test_markdown_body_size_is_the_primary_font_size() -> None:
    options = DisplaySetup.routing(MarkdownLinks.detached()).addons()
    assert options.with_markdown_options is not None
    regular = options.with_markdown_options.font_options.regular_size
    assert regular == FontLoader.BODY_SIZE


def test_code_blocks_are_set_smaller_than_body_text_so_more_of_a_line_fits() -> None:
    options = DisplaySetup.routing(MarkdownLinks.detached()).addons()
    assert options.with_markdown_options is not None
    fonts = options.with_markdown_options.font_options
    assert 0.0 < fonts.code_block_size_factor < 1.0
    assert fonts.code_size_factor == 1.0
