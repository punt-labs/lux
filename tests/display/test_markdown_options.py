"""The Display's markdown options follow the dialect the element asked for."""

from __future__ import annotations

from itertools import count
from typing import Literal, cast

import imgui_bundle
import pytest
from imgui_bundle import imgui

from punt_lux.display.fonts import FontLoader
from punt_lux.display.markdown_host import MarkdownHost
from punt_lux.display.setup import DisplaySetup
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.theme.style_writer import ImGuiStyleWriter
from punt_lux.wire.model.elements.markdown_option_groups import (
    MarkdownDialect,
    MarkdownSizes,
)
from tests.display.real_imgui_popups import RealImguiPopups

_LONG = "A heading far too long to be read whole in the narrow contents panel"
_DOC = f"# Top\n\ntext\n\n## {_LONG}\n\ntext\n\n## Short\n\ntext\n\n" + "".join(
    f"## Part {i}\n\ntext\n\n" for i in range(40)
)
_IDS = count()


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
    return host.options(dialect, sizes or MarkdownSizes())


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
    assert fonts.regular_size == FontLoader.size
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


class _Contents:
    """A real document with its contents list, in the panel or the drop-down."""

    def __init__(
        self,
        monkeypatch: pytest.MonkeyPatch,
        *,
        narrow: bool,
        doc: str = _DOC,
        theme: LuxTheme | None = None,
    ) -> None:
        # rich_md keeps a document's tab and scroll under its id, across contexts.
        ident = f"m{next(_IDS)}"
        self._ui = RealImguiPopups(monkeypatch)
        self._narrow = narrow
        host = self._ui._server._imgui_renderer_factory._markdown
        options = DisplaySetup.routing(host).addons().with_markdown_options
        assert options is not None
        imgui_bundle.rich_md.initialize_markdown(options)
        imgui_bundle.rich_md.get_font_loader_function()()
        if theme is not None:
            ImGuiStyleWriter(imgui).write(theme)
        document = {"narrow_width": 200} if narrow else {}
        spec = {"kind": "markdown", "id": ident, "content": doc, "document": document}
        self._ui.show_wire("f", spec, size=(900, 600))
        self._ui.frames(8)
        if narrow:
            self.click(200, 80)
        self.tips: list[str] = []
        real = imgui.text_unformatted

        def spy(text: str) -> None:
            self.tips.append(text)
            real(text)

        monkeypatch.setattr(imgui, "text_unformatted", spy)

    def click(self, x: float, y: float) -> None:
        io = imgui.get_io()
        io.add_mouse_pos_event(x, y)
        self._ui.frames(3)
        for down in (True, False):
            io.add_mouse_button_event(0, down)
            self._ui.frames(2)
        self._ui.frames(6)

    def hover_row(self, row: int) -> str:
        """Put the pointer on a row of the list and return the tooltip shown."""
        marker = "##Combo" if self._narrow else "##toc"
        window = next(
            w
            for w in self._ui.windows_back_to_front()
            if w.was_active and w.name.rsplit("/", 1)[-1].startswith(marker)
        )
        pitch = imgui.get_text_line_height() + imgui.get_style().item_spacing.y
        first = window.dc.cursor_start_pos.y + imgui.get_frame_height()
        y = first + pitch * row + pitch / 2
        imgui.get_io().add_mouse_pos_event(100, y)
        self._ui.frames(3)
        self.tips.clear()
        self._ui.frames(1)
        return "".join(self.tips)

    def scroll(self, notches: int) -> None:
        imgui.get_io().add_mouse_wheel_event(0, -notches)
        self._ui.frames(30)


@pytest.fixture(params=[False, True], ids=["panel", "drop-down"])
def contents(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> _Contents:
    return _Contents(monkeypatch, narrow=request.param)


def test_a_cut_heading_is_shown_whole_on_hover(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _Contents(monkeypatch, narrow=False).hover_row(1) == _LONG


def test_the_drop_down_shows_a_cut_heading_whole_too(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    long_one = _LONG * 3
    doc = _DOC.replace(_LONG, long_one)
    assert _Contents(monkeypatch, narrow=True, doc=doc).hover_row(1) == long_one


def test_a_heading_that_fits_shows_no_tooltip(contents: _Contents) -> None:
    assert contents.hover_row(2) == ""


def test_a_scrolled_list_still_names_the_hovered_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    long_one = "Part 9 goes on and on until the panel cannot possibly hold it all"
    doc = _DOC.replace("## Part 9\n", f"## {long_one}\n")
    listing = _Contents(monkeypatch, narrow=False, doc=doc)
    listing.hover_row(2)
    listing.scroll(2)
    seen = {listing.hover_row(row) for row in range(16)}
    assert long_one in seen and _LONG not in seen


def test_the_search_tab_shows_no_heading_tooltip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    listing = _Contents(monkeypatch, narrow=False)
    listing.hover_row(3)
    listing.click(148, 86)
    imgui.get_io().add_input_characters_utf8("text")
    listing._ui.frames(10)
    assert {listing.hover_row(row) for row in range(1, 8)} == {""}


@pytest.mark.parametrize("theme", [LuxTheme.dark(), LuxTheme.light()])
@pytest.mark.parametrize("narrow", [False, True], ids=["panel", "drop-down"])
def test_the_themes_lux_wears_show_the_cut_heading_on_any_row(
    monkeypatch: pytest.MonkeyPatch, theme: LuxTheme, narrow: bool
) -> None:
    long_one = _LONG * 3
    doc = _DOC.replace(_LONG, long_one)
    listing = _Contents(monkeypatch, narrow=narrow, doc=doc, theme=theme)
    # The first row is the current section, lit whether or not it is hovered.
    assert (listing.hover_row(1), listing.hover_row(2)) == (long_one, "")


@pytest.mark.parametrize("shift", [1, -1])
def test_rows_that_stop_matching_the_headings_show_no_tooltip(
    monkeypatch: pytest.MonkeyPatch, shift: int
) -> None:
    listing = _Contents(monkeypatch, narrow=False)
    real = imgui_bundle.rich_md.last_render_headings

    def off_by_one() -> list[imgui_bundle.rich_md.Heading]:
        headings = list(real())
        # As if the list drew one row more, or one fewer, above the pointer.
        return headings[shift:] if shift > 0 else [headings[-1], *headings]

    monkeypatch.setattr(imgui_bundle.rich_md, "last_render_headings", off_by_one)
    assert {listing.hover_row(row) for row in range(4)} == {""}


def test_a_deeper_heading_that_only_just_fits_shows_no_tooltip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    doc = "# Top\n\n## Part\n\n### Why Declarative Over Imperative\n\ntext\n"
    listing = _Contents(monkeypatch, narrow=False, doc=doc, theme=LuxTheme.dark())
    assert listing.hover_row(2) == ""
