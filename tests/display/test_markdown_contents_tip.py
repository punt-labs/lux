"""A contents list shows the whole of a heading its row cuts off."""

from __future__ import annotations

from itertools import count

import imgui_bundle
import pytest
from imgui_bundle import imgui

from punt_lux.display.setup import DisplaySetup
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.theme.style_writer import ImGuiStyleWriter
from tests.display.real_imgui_popups import RealImguiPopups

_LONG = "A heading far too long to be read whole in the narrow contents panel"
_DOC = f"# Top\n\ntext\n\n## {_LONG}\n\ntext\n\n## Short\n\ntext\n\n" + "".join(
    f"## Part {i}\n\ntext\n\n" for i in range(40)
)
_IDS = count()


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
