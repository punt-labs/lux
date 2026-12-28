"""Set a rich_md options value from a dialect and wire it to this Display."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.markdown_cell_ends import CellEnds

if TYPE_CHECKING:
    import imgui_bundle

    from punt_lux.display.markdown_font import MarkdownFont
    from punt_lux.display.markdown_images import MarkdownImages
    from punt_lux.display.markdown_links import MarkdownLinks
    from punt_lux.wire.model.elements.markdown_option_groups import (
        MarkdownDialect,
        MarkdownSizes,
    )

__all__ = ["ContextOptions"]


@final
class ContextOptions:
    """The parts of a rich_md context that call back into the Display."""

    _font: MarkdownFont
    _links: MarkdownLinks
    _images: MarkdownImages
    __slots__ = ("_font", "_images", "_links")

    def __new__(
        cls, font: MarkdownFont, links: MarkdownLinks, images: MarkdownImages
    ) -> Self:
        self = super().__new__(cls)
        self._font = font
        self._links = links
        self._images = images
        return self

    def apply(
        self,
        options: imgui_bundle.rich_md.MarkdownOptions,
        dialect: MarkdownDialect,
        sizes: MarkdownSizes,
    ) -> None:
        """Fill ``options`` from ``dialect`` and ``sizes``; route its callbacks here."""
        options.with_latex = dialect.latex
        options.autolinks = dialect.autolinks
        options.hard_soft_breaks = dialect.hard_breaks
        options.subscripts = dialect.subscripts
        options.superscripts = dialect.superscripts
        options.highlight = dialect.highlight
        options.foldable_headings = dialect.is_foldable
        options.foldable_headings_min_level = dialect.foldable_min_level
        self._font.apply_to(options.font_options, sizes)
        options.callbacks.on_open_link = self._links.open_link
        options.callbacks.on_heading = self._links.heading_painted
        if dialect.wikilinks:
            options.callbacks.on_wiki_link = self._links.open_wikilink
        options.callbacks.on_image = self._images.load
        options.callbacks.on_html_span = CellEnds.reached

    def resize(
        self, font: imgui_bundle.rich_md.MarkdownFontOptions, sizes: MarkdownSizes
    ) -> None:
        """Set the body size a context paints ``sizes`` at now."""
        self._font.resize(font, sizes)
