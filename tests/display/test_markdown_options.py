"""The Display's markdown options follow the dialect the element asked for."""

from __future__ import annotations

from typing import cast

from imgui_bundle import rich_md

from punt_lux.display.markdown_host import MarkdownHost
from punt_lux.display.setup import DisplaySetup
from punt_lux.wire.model.elements.markdown_option_groups import MarkdownDialect


def _options(dialect: MarkdownDialect | None = None) -> rich_md.MarkdownOptions:
    host = MarkdownHost.detached()
    if dialect is None:
        addons = DisplaySetup.routing(host).addons()
        assert addons.with_markdown_options is not None
        return cast("rich_md.MarkdownOptions", addons.with_markdown_options)
    return host.contexts.options(dialect, lambda _dir: None)


def test_math_is_on_by_default() -> None:
    assert _options().with_latex


def test_text_is_selectable_by_default() -> None:
    assert _options().selectable_text


def test_the_default_dialect_matches_rich_md_own_defaults() -> None:
    options, upstream = _options(), rich_md.MarkdownOptions()
    assert (options.subscripts, options.superscripts, options.highlight) == (
        upstream.subscripts,
        upstream.superscripts,
        upstream.highlight,
    )


def test_body_text_keeps_rich_md_own_size_and_headings() -> None:
    fonts = _options().font_options
    defaults = rich_md.MarkdownFontOptions()
    assert fonts.regular_size == defaults.regular_size
    assert list(fonts.header_size_factors) == list(defaults.header_size_factors)


def test_every_dialect_option_reaches_rich_md() -> None:
    options = _options(
        MarkdownDialect(
            latex=False,
            autolinks=False,
            hard_breaks=True,
            subscripts=True,
            superscripts=True,
            highlight=False,
            foldable_headings=True,
            foldable_min_level=3,
        )
    )
    assert (
        options.with_latex,
        options.autolinks,
        options.hard_soft_breaks,
        options.subscripts,
        options.superscripts,
        options.highlight,
        options.foldable_headings,
        options.foldable_headings_min_level,
    ) == (False, False, True, True, True, False, True, 3)


def test_wikilinks_are_parsed_only_when_the_dialect_asks() -> None:
    asked = _options(MarkdownDialect(wikilinks=True)).callbacks.on_wiki_link
    default = _options(MarkdownDialect()).callbacks.on_wiki_link
    assert (asked is None, default is None) == (False, True)
