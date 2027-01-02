"""Paint one markdown block's text: plain, as a document, or folded."""

from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import TYPE_CHECKING, Self, final

from imgui_bundle import imgui

from punt_lux.display.heading_arrival import HeadingArrival
from punt_lux.display.line_arrival import LineArrival
from punt_lux.display.live_context import LiveContext
from punt_lux.display.markdown_code_ink import CodeInk
from punt_lux.display.markdown_contents_tip import ContentsTip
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

__all__ = ["MarkdownBody"]

logger = logging.getLogger(__name__)


@final
class MarkdownBody:
    """The text of a block and the rich_md call that paints it."""

    _elem: MarkdownElement
    _texts: MarkdownTexts
    _folds: HeadingFolds
    _arrival: HeadingArrival
    _line: LineArrival
    _state: WidgetState
    __slots__ = ("_arrival", "_elem", "_folds", "_line", "_state", "_texts")

    def __new__(
        cls,
        elem: MarkdownElement,
        texts: MarkdownTexts,
        folds: HeadingFolds,
        state: WidgetState,
    ) -> Self:
        self = super().__new__(cls)
        self._arrival = HeadingArrival(state, elem.id)
        self._line = LineArrival(state, elem.id)
        self._elem = elem
        self._texts = texts
        self._folds = folds
        self._state = state
        return self

    def fill(self, view: MarkdownSourceView, scene: HubScopedKey) -> bool:
        """Draw a lone listing that asks to fill, and report whether this was one."""
        if not self._elem.features.fill:
            return False
        text = self._texts.of(self._elem)
        listing = FencedListing.of(text)
        if listing is None:
            return False
        with self._dressed():
            marked = view.draw(listing, self._elem.id, scene, self._state)
        # The editor moves on its next frame, once it knows how tall a line is.
        self._line.apply(marked, self._elem.features.start_line, text)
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
    def _go_to(slug: str) -> bool:
        """Put the heading of ``slug`` at the top; none of that name, the start.

        Return whether there is one; ``#`` asks for the start itself.
        """
        import imgui_bundle  # optional extra, absent on stripped builds

        for heading in imgui_bundle.rich_md.last_render_headings():
            if heading.slug == slug:
                if heading.hidden:
                    imgui_bundle.rich_md.fold_all_headings(folded=False)
                imgui.set_scroll_y(heading.y)
                return True
        imgui.set_scroll_y(0.0)
        return slug == "#"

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
            if (
                self._arrival.is_due(settings.start_at, text)
                and not self._go_to(settings.start_at)
                and self._arrival.is_spent
            ):
                # The slug is the document's own words, so it stays out of the log.
                logger.info("no drawn heading has the slug asked for; showing the top")
        if settings.toc:
            ContentsTip(self._elem.id, settings.toc_max_level).show()
