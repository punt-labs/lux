"""Paint one markdown block's text: plain, as a document, or folded."""

from __future__ import annotations

import ctypes
from contextlib import contextmanager
from typing import TYPE_CHECKING, Self, final

import numpy as np
from imgui_bundle import imgui

from punt_lux.display.heading_arrival import HeadingArrival
from punt_lux.display.live_context import LiveContext
from punt_lux.display.markdown_code_ink import CodeInk
from punt_lux.display.markdown_link_ink import LinkInk
from punt_lux.display.markdown_source_view import FencedListing
from punt_lux.display.theme.worn_palette import WornPalette

if TYPE_CHECKING:
    from collections.abc import Generator

    from punt_lux.display.heading_folds import HeadingFolds
    from punt_lux.display.markdown_source_view import MarkdownSourceView
    from punt_lux.display.markdown_texts import MarkdownTexts
    from punt_lux.display.replica.widget_state import WidgetState
    from punt_lux.wire.model.elements.markdown import MarkdownElement
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["ContentsTip", "MarkdownBody"]


@final
class MarkdownBody:
    """The text of a block and the rich_md call that paints it."""

    _elem: MarkdownElement
    _texts: MarkdownTexts
    _folds: HeadingFolds
    _arrival: HeadingArrival
    __slots__ = ("_arrival", "_elem", "_folds", "_texts")

    def __new__(
        cls,
        elem: MarkdownElement,
        texts: MarkdownTexts,
        folds: HeadingFolds,
        state: WidgetState,
    ) -> Self:
        self = super().__new__(cls)
        self._arrival = HeadingArrival(state, elem.id)
        self._elem = elem
        self._texts = texts
        self._folds = folds
        return self

    def fill(self, view: MarkdownSourceView, scene: HubScopedKey) -> bool:
        """Draw a lone listing that asks to fill, and report whether this was one."""
        if not self._elem.features.fill:
            return False
        listing = FencedListing.of(self._texts.of(self._elem))
        if listing is None:
            return False
        with self._dressed():
            view.draw(listing, self._elem.id, scene)
        return True

    def paint(self) -> None:
        """Paint the block as the features it set ask."""
        import imgui_bundle  # optional extra, absent on stripped builds

        features = self._elem.features
        text = self._texts.of(self._elem)
        if features.document is not None:
            self._document(text)
        elif features.fold is not None:
            options = imgui_bundle.rich_md.FoldingTextOptions()
            options.start_folded = features.fold.start_folded
            options.fold_on_click_elsewhere = features.fold.fold_on_click_elsewhere
            options.animation_seconds = features.fold.animation_seconds
            with self._dressed():
                imgui_bundle.rich_md.render_folding(self._elem.id, text, options)
        else:
            with self._dressed():
                imgui_bundle.rich_md.render_raw(text)
            self._fold_headings()

    @staticmethod
    @contextmanager
    def _dressed() -> Generator[None]:
        """Hold around a rich_md call: links, code and task ticks take the palette.

        A task list's box sits on the page, so its tick is drawn in ink, not in
        the colour a filled box draws its tick in.
        """
        import imgui_bundle  # optional extra, absent on stripped builds

        with (
            LinkInk(imgui, imgui_bundle.rich_md).over(),
            CodeInk(imgui, imgui_bundle.imgui_color_text_edit.TextEditor).over(),
        ):
            ink = WornPalette.current().ink.as_tuple()
            imgui.push_style_color(imgui.Col_.check_mark.value, ink)
            try:
                yield
            finally:
                imgui.pop_style_color()

    @staticmethod
    def _fitted_height(lines: int) -> float:
        """Return the pane height in a frame that sizes to content, else 0 (fill)."""
        if LiveContext().is_fitting_content:
            return lines * imgui.get_text_line_height_with_spacing()
        return 0.0

    def _fold_headings(self) -> None:
        """Fold every foldable heading when the block opens folded."""
        import imgui_bundle  # optional extra, absent on stripped builds

        if self._folds.is_due(self._elem):
            imgui_bundle.rich_md.fold_all_headings(folded=True)

    @staticmethod
    def _go_to(slug: str) -> None:
        """Put the heading of ``slug`` at the top; none of that name, the start."""
        import imgui_bundle  # optional extra, absent on stripped builds

        for heading in imgui_bundle.rich_md.last_render_headings():
            if heading.slug == slug:
                if heading.hidden:
                    imgui_bundle.rich_md.fold_all_headings(folded=False)
                imgui.set_scroll_y(heading.y)
                return
        imgui.set_scroll_y(0.0)

    def _document(self, text: str) -> None:
        """Paint the text as a document: contents panel, search, scrolling."""
        import imgui_bundle  # optional extra, absent on stripped builds

        settings = self._elem.features.document
        if settings is None:
            return
        options = imgui_bundle.rich_md.DocumentOptions()
        options.toc = settings.toc
        options.toc_min_headings = settings.toc_min_headings
        options.toc_max_level = settings.toc_max_level
        options.narrow_width = settings.narrow_width
        options.search = settings.search
        options.scroll_animation = imgui_bundle.rich_md.ScrollAnimation[
            settings.scroll_animation
        ]
        options.scroll_animation_seconds = settings.scroll_animation_seconds
        options.scroll_anchoring = settings.scroll_anchoring
        options.foldable_headings = self._elem.features.dialect.is_foldable
        height = self._fitted_height(settings.lines)
        with imgui_bundle.rich_md.document(
            self._elem.id, imgui.ImVec2(0.0, height), options
        ):
            with self._dressed():
                imgui_bundle.rich_md.render_raw(text)
            self._fold_headings()
            if self._arrival.is_due(settings.start_at, text):
                self._go_to(settings.start_at)
        if settings.toc:
            ContentsTip(self._elem.id, settings.toc_max_level).show()


type _Vertices = np.ndarray[tuple[int], np.dtype[np.void]]


@final
class DrawnList:
    """A contents list as rich_md drew it, which is all it says about its rows."""

    _window: imgui.internal.Window
    # A copy of the list's vertices, read as one block: hundreds of rows' worth
    # of glyphs are too many to fetch one at a time on every frame.
    _vertices: _Vertices
    __slots__ = ("_vertices", "_window")

    def __new__(cls, window: imgui.internal.Window) -> Self:
        self = super().__new__(cls)
        drawn = window.draw_list.vtx_buffer
        uv, pos = imgui.VERTEX_BUFFER_UV_OFFSET, imgui.VERTEX_BUFFER_POS_OFFSET
        layout = np.dtype(
            {
                "names": ["x", "y", "u", "v", "col"],
                "formats": ["f4", "f4", "f4", "f4", "u4"],
                "offsets": [pos, pos + 4, uv, uv + 4, imgui.VERTEX_BUFFER_COL_OFFSET],
                "itemsize": imgui.VERTEX_SIZE,
            }
        )
        block = ctypes.string_at(drawn.data_address(), drawn.size() * imgui.VERTEX_SIZE)
        self._window = window
        self._vertices = np.frombuffer(block, dtype=layout)
        return self

    def cut_row(self, headings: list[str]) -> str:
        """Return the heading under the pointer if its row cuts it, else nothing."""
        top, height = self._lit()
        words = self._drawn_in(imgui.Col_.text)
        words = words[(words["y"] >= top) & (words["y"] <= top + height)]
        if not words.size or self._is_searching():
            return ""
        # Rows are as tall as their highlight, under one row of tabs.
        first = self._window.dc.cursor_start_pos.y + imgui.get_frame_height()
        row = round((top - first) / height)
        if not 0 <= row < len(headings) or not self._spells(words, headings[row]):
            return ""
        return headings[row] if self._is_cut(words, headings[row]) else ""

    def _is_cut(self, words: _Vertices, heading: str) -> bool:
        """Report whether the row's words run past the edge of the list.

        Judged from what was drawn: the list's font is not the one a width could
        be measured in here. A glyph wholly past the edge is not drawn at all,
        so letters can be missing with the last one drawn just short of it.
        """
        right = self._window.inner_clip_rect.max.x
        last = float(words["x"].max())
        missing = words.size // 4 < len("".join(heading.split()))
        return last > right or (missing and last > right - imgui.get_font_size())

    @staticmethod
    def _spells(words: _Vertices, heading: str) -> bool:
        """Report whether the glyphs drawn on a row are the start of ``heading``.

        Counting rows trusts how rich_md lays them out; reading the letters back
        is what keeps a changed layout from naming the wrong heading. The list's
        font is not to hand, so the check is that glyphs and letters pair off:
        one picture for each letter and one letter for each picture.
        """
        corners = words[::4]  # a glyph is four vertices, the top left first
        drawn = list(zip(corners["u"].tolist(), corners["v"].tolist(), strict=True))
        letters = [c for c in heading if not c.isspace()][: len(drawn)]
        if len(letters) != len(drawn):
            return False
        pairs = set(zip(drawn, letters, strict=True))
        return len(pairs) == len(set(drawn)) == len(set(letters))

    def _lit(self) -> tuple[float, float]:
        """Return the top and height of the highlight under the pointer, else zeros.

        A theme may light the current section in the hover colour, so only the
        band around the pointer counts.
        """
        pointer = imgui.get_mouse_pos().y
        ys = self._drawn_in(imgui.Col_.header_hovered)["y"]
        above, below = ys[ys <= pointer], ys[ys >= pointer]
        if not above.size or not below.size:
            return 0.0, 0.0
        top = float(above.max())
        height = float(below.min()) - top
        # Taller than a row is the gap between two lit rows.
        return (top, height) if 0 < height < 2 * imgui.get_frame_height() else (0, 0)

    def _drawn_in(self, color: imgui.Col_) -> _Vertices:
        ink = imgui.get_color_u32(color.value)
        found: _Vertices = self._vertices[self._vertices["col"] == ink]
        return found

    def _is_searching(self) -> bool:
        """Report the Search tab, whose rows are matches rather than headings.

        The chosen tab is the one filled in a selected-tab colour, so Contents
        is showing when that fill reaches into the first tab's place.
        """
        start = self._window.dc.cursor_start_pos
        edge = start.x + imgui.calc_text_size("Contents").x
        below = start.y + imgui.get_frame_height()
        chosen = (imgui.Col_.tab_selected, imgui.Col_.tab_dimmed_selected)
        return not any(
            ((fill["x"] < edge) & (fill["y"] < below)).any()
            for fill in map(self._drawn_in, chosen)
        )


@final
class ContentsTip:
    """The whole of a heading that a document's contents list cuts off."""

    _elem_id: str
    _max_level: int
    __slots__ = ("_elem_id", "_max_level")

    def __new__(cls, elem_id: str, max_level: int) -> Self:
        self = super().__new__(cls)
        self._elem_id = elem_id
        self._max_level = max_level
        return self

    def show(self) -> None:
        """Show a tooltip when the pointer is on a heading too long for its row.

        Call just after the document is drawn, in the window that holds it.
        """
        context = imgui.get_current_context()
        # ImGui types the hovered window as present; there is often none.
        window = context and context.hovered_window
        if not window or not self._is_list(window):
            return
        heading = DrawnList(window).cut_row(self._headings())
        if heading and imgui.begin_tooltip():
            imgui.text_unformatted(heading)
            imgui.end_tooltip()

    def _headings(self) -> list[str]:
        """Return the headings the list shows, in its order."""
        import imgui_bundle  # optional extra, absent on stripped builds

        return [
            heading.text
            for heading in imgui_bundle.rich_md.last_render_headings()
            if heading.level <= self._max_level
        ]

    def _is_list(self, window: imgui.internal.Window) -> bool:
        """Report whether ``window`` holds this document's contents list."""
        here = imgui.internal.get_current_window().name
        parent = window.parent_window
        kind = window.name.rsplit("/", 1)[-1]
        # The side panel, or the drop-down that stands for it on a narrow page.
        return kind.startswith(("##toc", "##Combo")) and bool(
            parent and parent.name.startswith(f"{here}/{self._elem_id}_")
        )
