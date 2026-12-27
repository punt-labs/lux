"""The Display's markdown options follow the dialect the element asked for."""

from __future__ import annotations

from typing import Literal, cast

import imgui_bundle
import pytest

from punt_lux.display.fonts import FontLoader
from punt_lux.display.markdown_host import MarkdownHost
from punt_lux.display.setup import DisplaySetup
from punt_lux.wire.model.elements.markdown_option_groups import (
    MarkdownDialect,
    MarkdownSizes,
)


def _options(
    dialect: MarkdownDialect | None = None, sizes: MarkdownSizes | None = None
) -> imgui_bundle.rich_md.MarkdownOptions:
    host = MarkdownHost.detached()
    if dialect is None:
        addons = DisplaySetup.routing(host).addons()
        assert addons.with_markdown_options is not None
        return cast(
            "imgui_bundle.rich_md.MarkdownOptions", addons.with_markdown_options
        )
    return host.options(dialect, sizes or MarkdownSizes(), lambda _dir: None)


def test_math_is_on_by_default() -> None:
    assert _options().with_latex


def test_text_is_selectable_by_default() -> None:
    assert _options().selectable_text


def test_the_default_dialect_matches_rich_md_own_defaults() -> None:
    options, upstream = _options(), imgui_bundle.rich_md.MarkdownOptions()
    assert (options.subscripts, options.superscripts, options.highlight) == (
        upstream.subscripts,
        upstream.superscripts,
        upstream.highlight,
    )


def test_body_text_takes_the_interface_size_and_rich_md_headings() -> None:
    fonts = _options().font_options
    defaults = imgui_bundle.rich_md.MarkdownFontOptions()
    assert fonts.regular_size == FontLoader.BODY_SIZE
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
            headings="foldable",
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


def test_every_size_reaches_rich_md() -> None:
    sizes = MarkdownSizes(
        regular_size=20.0,
        header_size_factors=(2.0, 1.8, 1.6, 1.4, 1.2, 1.0),
        code_size_factor=0.8,
        code_block_size_factor=0.7,
    )
    fonts = _options(MarkdownDialect(), sizes).font_options
    assert (
        fonts.regular_size,
        list(fonts.header_size_factors),
        fonts.code_size_factor,
        fonts.code_block_size_factor,
    ) == pytest.approx((20.0, [2.0, 1.8, 1.6, 1.4, 1.2, 1.0], 0.8, 0.7))


@pytest.mark.parametrize(
    ("headings", "foldable"), [("plain", False), ("foldable", True), ("folded", True)]
)
def test_headings_fold_arrows_follow_the_dialect(
    headings: Literal["plain", "foldable", "folded"], foldable: bool
) -> None:
    assert _options(MarkdownDialect(headings=headings)).foldable_headings is foldable
