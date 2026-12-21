"""Paint one markdown block's text: plain, as a document, or folded."""

from __future__ import annotations

import textwrap
from pathlib import Path
from typing import TYPE_CHECKING, Self, final

from imgui_bundle import imgui

from punt_lux.display.live_context import LiveContext
from punt_lux.display.markdown_files import MarkdownFiles

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.markdown import MarkdownElement

__all__ = ["MarkdownBody"]


@final
class MarkdownBody:
    """The text of a block and the rich_md call that paints it.

    Embeds (``![[file]]``) are replaced only when the block named a
    ``files_root``, and only with files from below it.
    """

    _elem: MarkdownElement
    __slots__ = ("_elem",)

    def __new__(cls, elem: MarkdownElement) -> Self:
        self = super().__new__(cls)
        self._elem = elem
        return self

    def paint(self) -> None:
        """Paint the block as the features it set ask."""
        from imgui_bundle import rich_md  # optional extra, absent on stripped builds

        features = self._elem.features
        text = self._text()
        if features.document is not None:
            self._document(text)
        elif features.fold is not None:
            options = rich_md.FoldingTextOptions()
            options.start_folded = features.fold.start_folded
            options.fold_on_click_elsewhere = features.fold.fold_on_click_elsewhere
            rich_md.render_folding(self._elem.id, text, options)
        else:
            rich_md.render_raw(text)

    def _text(self) -> str:
        """Return the source with its common indent removed and its embeds resolved."""
        from imgui_bundle import rich_md  # optional extra, absent on stripped builds

        text = textwrap.dedent(self._elem.content)
        root = self._elem.features.sources.files_root
        if not root:
            return text
        # An embed must name a file beside or below a document, so the text is
        # given a (never read) name inside the root.
        return rich_md.resolve_transclusions(
            text, MarkdownFiles(root).text, str(Path(root) / "document.md"), root
        )

    @staticmethod
    def _fitted_height(lines: int) -> float:
        """Return the pane height in a frame that sizes to content, else 0 (fill)."""
        if LiveContext().is_fitting_content:
            return lines * imgui.get_text_line_height_with_spacing()
        return 0.0

    def _document(self, text: str) -> None:
        """Paint the text as a document: contents panel, search, scrolling."""
        from imgui_bundle import rich_md  # optional extra, absent on stripped builds

        settings = self._elem.features.document
        if settings is None:
            return
        options = rich_md.DocumentOptions()
        options.toc = settings.toc
        options.toc_min_headings = settings.toc_min_headings
        options.toc_max_level = settings.toc_max_level
        options.search = settings.search
        options.foldable_headings = settings.foldable_headings
        height = self._fitted_height(settings.lines)
        with rich_md.document(self._elem.id, imgui.ImVec2(0.0, height), options):
            rich_md.render_raw(text)
