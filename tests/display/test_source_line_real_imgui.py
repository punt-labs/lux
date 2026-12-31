"""A file opens at its line: a listing shows it, a document the heading above it.

A source listing told to start at a line shows it, marked, once. Files finds a
document's heading by slug, so it has to spell one as the drawn document does.
"""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

import imgui_bundle
import pytest
from imgui_bundle import imgui

from punt_lux.display.markdown_source_view import MarkdownSourceView
from punt_lux.display.setup import DisplaySetup
from punt_lux.display.theme.palette import Palette
from punt_lux.display.theme.worn_palette import WornPalette
from punt_lux_files.headings import MarkdownHeadings
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.display.line_arrival import MarkedEditor
    from punt_lux.display.markdown_source_view import FencedListing
    from punt_lux.display.replica.widget_state import WidgetState
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

_Editor = imgui_bundle.imgui_color_text_edit.TextEditor
_WASH = 70  # the band's opacity
_CODE = "```python\n" + "".join(f"x{n} = {n}\n" for n in range(1, 301)) + "```"


_DOC = """# Hello, World!

## `code_span` and *em* and __bold__ [link](http://x.y) ![img](z.png)

## A_b snake_case  C++ & C#

## Déjà vu — 中文 1.2.3

## Hello, World!

## Hello, World!-1

## Hello, World!

Setext one
==========

Setext <b>two</b>
---

## trailing ##

> ## quoted

- ## listed

## ~~struck~~ :smile: &amp; \\* $x^2$ ==hi== <http://a.b>

## _under_ [ref][r] https://bare.example.com

## Cost $5 and $6

## The mcp__lux__ping tool, __bold__ and a__b

A title over
two lines
---

> [!NOTE]
> ```sh
> - ```
> ```

## After a quoted fence

- an item that
  wraps
---

## Build [![CI](ci.svg)](https://x/y)

## [![CI](ci.svg)](https://x/y) [![Docs](d.svg)](u) Badges first

## [a [b] c](u) ![](logo.png) bare

[r]: http://r
"""


@dataclass(frozen=True, slots=True)
class Ink:
    """One drawn vertex: where it is and its packed colour."""

    x: float
    y: float
    packed: int

    @classmethod
    def of(cls, vertex: imgui.ImDrawVert) -> Self:
        return cls(vertex.pos.x, vertex.pos.y, vertex.col)


_THEMES = pytest.mark.parametrize(
    "theme", [Palette.dark(), Palette.light()], ids=["dk", "lt"]
)


@_THEMES
def test_the_marked_number_reads_like_its_neighbours(
    monkeypatch: pytest.MonkeyPatch, theme: Palette
) -> None:
    monkeypatch.setattr(WornPalette, "_palette", theme)
    listing = _Listing(monkeypatch)
    listing.show(150)

    band, marked, others = listing.gutter(theme)
    number = Counter(o.packed for o in others).most_common(1)[0][0]
    left = min(v.x for v in band)
    amber_left_of_the_band = [v for v in listing.amber(theme) if v.x < left]
    listing.destroy()

    assert {n.packed for n in marked} == {number}
    assert amber_left_of_the_band == []


def test_nothing_of_the_mark_is_drawn_outside_the_listing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(WornPalette, "_palette", Palette.dark())
    listing = _Listing(monkeypatch)
    listing.show(150)

    outside = listing.amber_outside(Palette.dark())
    listing.destroy()

    assert outside == []


def test_the_mark_follows_a_change_of_theme(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(WornPalette, "_palette", Palette.dark())
    listing = _Listing(monkeypatch)
    listing.show(150)

    monkeypatch.setattr(WornPalette, "_palette", Palette.light())
    listing.show()
    band, _, _ = listing.gutter(Palette.light())
    old = listing.amber(Palette.dark())
    listing.destroy()

    assert band
    assert old == []


def test_after_another_page_the_mark_is_there_in_the_theme_now_worn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(WornPalette, "_palette", Palette.dark())
    listing = _Listing(monkeypatch)
    listing.show(150)
    listing.show(page="other")

    monkeypatch.setattr(WornPalette, "_palette", Palette.light())
    listing.show()
    band, _, _ = listing.gutter(Palette.light())
    old = listing.amber(Palette.dark())
    listing.destroy()

    assert band
    assert old == []


def test_a_closed_window_takes_its_mark_with_it(listing: _Listing) -> None:
    listing.show(150)
    listing.close()

    listing.show()

    assert not listing.editor.has_markers()


def test_opening_the_file_without_a_line_clears_the_mark(listing: _Listing) -> None:
    listing.show(150)

    listing.show(worth_a_look=True)

    assert not listing.editor.has_markers()


def test_opening_it_without_a_line_from_another_page_clears_the_mark(
    listing: _Listing,
) -> None:
    listing.show(150)
    listing.show(page="other")

    listing.show(worth_a_look=True)

    assert not listing.editor.has_markers()


def test_a_look_at_another_file_leaves_the_mark_for_the_way_back(
    listing: _Listing,
) -> None:
    listing.show(150)
    listing.show(page="other", worth_a_look=True)

    listing.show()

    assert listing.editor.has_markers()


@pytest.mark.parametrize(
    ("start_at", "misses"), [("nowhere", 1), ("title", 0), ("#", 0)]
)
def test_a_slug_no_heading_has_is_logged_once(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    start_at: str,
    misses: int,
) -> None:
    ui = RealImguiPopups(monkeypatch)
    imgui_bundle.rich_md.initialize_markdown(imgui_bundle.rich_md.MarkdownOptions())
    imgui_bundle.rich_md.get_font_loader_function()()
    spec = {
        "kind": "markdown",
        "id": "doc",
        "content": "# Title\n\nwords\n",
        "document": {"start_at": start_at},
    }
    with caplog.at_level(logging.DEBUG, logger="punt_lux.display.markdown_body"):
        ui.show_wire("f", spec, size=(600, 500))
        ui.frames(12)
    imgui_bundle.rich_md.de_initialize_markdown()
    ui.destroy()

    said = [r for r in caplog.records if r.name == "punt_lux.display.markdown_body"]
    assert len(said) == misses


class _Listing:
    """One real filling listing, and the editor that draws it."""

    _ui: RealImguiPopups
    _editors: list[_Editor]

    def __new__(cls, monkeypatch: pytest.MonkeyPatch) -> Self:
        self = super().__new__(cls)
        self._ui = RealImguiPopups(monkeypatch)
        imgui_bundle.rich_md.initialize_markdown(imgui_bundle.rich_md.MarkdownOptions())
        imgui_bundle.rich_md.get_font_loader_function()()
        self._editors = []
        real = MarkdownSourceView.draw

        def spy(
            view: MarkdownSourceView,
            listing: FencedListing,
            elem_id: str,
            scene: HubScopedKey,
            state: WidgetState,
        ) -> MarkedEditor[_Editor]:
            marked = real(view, listing, elem_id, scene, state)
            self._editors.append(marked.editor)
            return marked

        monkeypatch.setattr(MarkdownSourceView, "draw", spy)
        return self

    def show(
        self, line: int = 0, *, page: str = "src", worth_a_look: bool = False
    ) -> None:
        spec: dict[str, object] = {
            "kind": "markdown",
            "id": page,
            "content": _CODE,
            "fill": True,
        }
        if line:
            spec["start_line"] = line
        self._ui.show_wire("f", spec, size=(600, 500), worth_a_look=worth_a_look)
        self._ui.frames(8)

    def destroy(self) -> None:
        imgui_bundle.rich_md.de_initialize_markdown()
        self._ui.destroy()

    @property
    def editor(self) -> _Editor:
        return self._editors[-1]

    @property
    def shown(self) -> range:
        """Return the 1-based lines on screen."""
        first = self.editor.get_first_visible_row() + 1
        return range(first, self.editor.get_last_visible_row() + 2)

    def _window(self) -> imgui.internal.Window:
        """Return the editor's own window, the one that scrolls furthest."""
        return max(
            (
                w
                for w in self._ui.windows_back_to_front()
                if w.was_active and w.scroll_max.y > 0
            ),
            key=lambda w: float(w.scroll_max.y),
        )

    def close(self) -> None:
        """Close the frame, as the person does."""
        self._ui.dispose_frame("f")
        self._ui.frames(4)

    def amber(self, theme: Palette) -> list[Ink]:
        """Return the listing's vertices painted in ``theme``'s mark colour."""
        return self._amber_of(self._window(), theme)

    def amber_outside(self, theme: Palette) -> list[Ink]:
        """Return the see-through mark-coloured vertices of every other window."""
        listing = self._window().name
        return [
            ink
            for window in self._ui.windows_back_to_front()
            if window.was_active and window.name != listing
            for ink in self._amber_of(window, theme)
            if ink.packed >> 24 == _WASH
        ]

    def gutter(self, theme: Palette) -> tuple[list[Ink], list[Ink], list[Ink]]:
        """Return the band, the marked line's number and the other numbers."""
        band = [v for v in self.amber(theme) if v.packed >> 24 == _WASH]
        left = min(v.x for v in band)
        top, bottom = min(v.y for v in band), max(v.y for v in band)
        solid = [
            v
            for v in self._drawn(self._window())
            if v.packed >> 24 == 255 and v.x < left
        ]
        marked = [s for s in solid if top <= s.y <= bottom]
        return band, marked, [s for s in solid if not top <= s.y <= bottom]

    def _amber_of(self, window: imgui.internal.Window, theme: Palette) -> list[Ink]:
        amber = int.from_bytes(bytes(theme.warning.bytes), "little")
        return [
            v
            for v in self._drawn(window)
            if v.packed & 0xFFFFFF == amber and v.packed >> 24
        ]

    @staticmethod
    def _drawn(window: imgui.internal.Window) -> list[Ink]:
        buffer = window.draw_list.vtx_buffer
        return [Ink.of(buffer[i]) for i in range(buffer.size())]

    def wheel(self, notches: int) -> None:
        window = self._window()
        io = imgui.get_io()
        io.add_mouse_pos_event(window.pos.x + 100, window.pos.y + 100)
        self._ui.frames(2)
        io.add_mouse_wheel_event(0, -notches)
        self._ui.frames(30)


@pytest.fixture
def listing(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Listing]:
    built = _Listing(monkeypatch)
    yield built
    built.destroy()


def test_the_line_is_in_view_and_marked(listing: _Listing) -> None:
    listing.show(150)

    assert 150 in listing.shown
    assert listing.shown.start > 100
    assert listing.editor.has_markers()


def test_a_line_past_the_end_shows_the_end(listing: _Listing) -> None:
    listing.show(5000)

    assert 300 in listing.shown


def test_without_a_line_the_listing_opens_at_the_top(listing: _Listing) -> None:
    listing.show()

    assert listing.shown.start == 1
    assert not listing.editor.has_markers()


def test_the_person_then_scrolls_freely(listing: _Listing) -> None:
    listing.show(150)
    listing.wheel(20)
    moved = listing.shown.start
    assert 150 not in listing.shown

    listing.show(150)
    assert listing.shown.start == moved
    listing.show()
    assert listing.shown.start == moved


def test_asking_for_a_look_returns_to_the_line(listing: _Listing) -> None:
    listing.show(150)
    listing.wheel(20)

    listing.show(150, worth_a_look=True)

    assert 150 in listing.shown


def test_a_new_line_moves_the_mark(listing: _Listing) -> None:
    listing.show(150)

    listing.show(20)

    assert 20 in listing.shown
    assert listing.editor.has_markers()


def test_files_spells_every_slug_as_the_drawn_document_does(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ui = RealImguiPopups(monkeypatch)
    host = ui._server._imgui_renderer_factory._markdown
    options = DisplaySetup.routing(host).addons().with_markdown_options
    assert options is not None
    imgui_bundle.rich_md.initialize_markdown(options)
    imgui_bundle.rich_md.get_font_loader_function()()
    drawn: list[str] = []
    real = imgui_bundle.rich_md.render_raw

    def spy(text: str) -> None:
        real(text)
        drawn[:] = [h.slug for h in imgui_bundle.rich_md.last_render_headings()]

    monkeypatch.setattr(imgui_bundle.rich_md, "render_raw", spy)
    spec = {"kind": "markdown", "id": "slugs", "content": _DOC, "document": {}}
    ui.show_wire("f", spec, size=(900, 900))
    ui.frames(4)
    imgui_bundle.rich_md.de_initialize_markdown()
    ui.destroy()

    assert [heading.slug for heading in MarkdownHeadings.of(_DOC)] == drawn
