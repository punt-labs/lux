"""The fonts and type sizes a rich_md context draws with."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.display.fonts import FontLoader

if TYPE_CHECKING:
    import imgui_bundle

    from punt_lux.wire.model.elements.markdown_option_groups import MarkdownSizes

__all__ = ["MarkdownFont"]


class MarkdownFont:
    """Lend rich_md the interface's fonts, so a frame mixing both shows one face."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def apply_to(
        self, font: imgui_bundle.rich_md.MarkdownFontOptions, sizes: MarkdownSizes
    ) -> None:
        """Set the fonts and sizes a new context is made with.

        Without a loaded face rich_md is left the one it ships.
        """
        if FontLoader.face is not None:
            FontLoader.face.lend_to(font)
            font.code_font = FontLoader.code
        font.header_size_factors[:] = sizes.header_size_factors
        font.code_size_factor = sizes.code_size_factor
        font.code_block_size_factor = sizes.code_block_size_factor
        self.resize(font, sizes)

    @staticmethod
    def resize(
        font: imgui_bundle.rich_md.MarkdownFontOptions, sizes: MarkdownSizes
    ) -> None:
        """Set the body size: the interface's, or the element's own.

        A size the element asks for is one at the default interface size, so it
        grows with the interface as everything else does.
        """
        chosen = FontLoader.size / FontLoader.default_size
        font.regular_size = sizes.body_px(FontLoader.default_size) * chosen
