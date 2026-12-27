"""Paint one markdown block's text: plain, as a document, or folded."""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING, Self, final

from imgui_bundle import imgui

from punt_lux.display.live_context import LiveContext
from punt_lux.display.markdown_code_ink import CodeInk
from punt_lux.display.markdown_link_ink import LinkInk
from punt_lux.display.theme.worn_palette import WornPalette

if TYPE_CHECKING:
    from collections.abc import Generator

    from punt_lux.display.heading_folds import HeadingFolds
    from punt_lux.display.markdown_texts import MarkdownTexts
    from punt_lux.wire.model.elements.markdown import MarkdownElement

__all__ = ["MarkdownBody"]


@final
class MarkdownBody:
    """The text of a block and the rich_md call that paints it."""

    _elem: MarkdownElement
    _texts: MarkdownTexts
    _folds: HeadingFolds
    __slots__ = ("_elem", "_folds", "_texts")

    def __new__(
        cls, elem: MarkdownElement, texts: MarkdownTexts, folds: HeadingFolds
    ) -> Self:
        self = super().__new__(cls)
        self._elem = elem
        self._texts = texts
        self._folds = folds
        return self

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
