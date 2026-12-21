"""The Display turns on every rich_md capability that needs no wire field."""

from __future__ import annotations

from typing import cast

from imgui_bundle import rich_md

from punt_lux.display.markdown_links import MarkdownLinks
from punt_lux.display.setup import DisplaySetup


def _options() -> rich_md.MarkdownOptions:
    addons = DisplaySetup.routing(MarkdownLinks.detached()).addons()
    assert addons.with_markdown_options is not None
    return cast("rich_md.MarkdownOptions", addons.with_markdown_options)


def test_math_is_on() -> None:
    assert _options().with_latex


def test_subscripts_and_superscripts_are_on() -> None:
    options = _options()
    assert options.subscripts
    assert options.superscripts


def test_text_is_selectable() -> None:
    assert _options().selectable_text


def test_body_text_keeps_rich_md_own_size_and_headings() -> None:
    fonts = _options().font_options
    defaults = rich_md.MarkdownFontOptions()
    assert fonts.regular_size == defaults.regular_size
    assert list(fonts.header_size_factors) == list(defaults.header_size_factors)
