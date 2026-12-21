"""Faces for rich_md: the packaged Inter, with the packaged DejaVu merged under it."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, Self

from punt_lux.display.fonts import FontLoader
from punt_lux.display.packaged_fonts import PackagedFonts

if TYPE_CHECKING:
    from collections.abc import Callable

    from imgui_bundle import rich_md

    from punt_lux.wire.model.elements.markdown_option_groups import MarkdownSizes

__all__ = ["MarkdownFont"]

logger = logging.getLogger(__name__)


class MarkdownFont:
    """The fallback font's file and its rich_md wiring."""

    _dir: Path
    __slots__ = ("_dir",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._dir = Path(__file__).parent / "fonts"
        return self

    @property
    def search_dir(self) -> Path:
        """The directory added to HelloImGui's asset search paths."""
        return self._dir

    def apply_to(
        self,
        options: rich_md.MarkdownOptions,
        register: Callable[[str], None],
        sizes: MarkdownSizes,
    ) -> None:
        """Set the type sizes and faces; register the font dir.

        ``register`` is HelloImGui's ``add_assets_search_path``, injected so this
        module needs no imgui-bundle import. A missing file is left out (warned):
        pointing rich_md at it would fail deep in the runner and kill the window.
        """
        font = options.font_options
        font.regular_size = sizes.body_px(FontLoader.BODY_SIZE)
        font.header_size_factors[:] = sizes.header_size_factors
        font.code_size_factor = sizes.code_size_factor
        font.code_block_size_factor = sizes.code_block_size_factor
        PackagedFonts(self._dir).wire(font, register)
