"""Glyph fallback for rich_md: the packaged DejaVu merged under its Roboto."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, Final, Self

if TYPE_CHECKING:
    from collections.abc import Callable

    from imgui_bundle import rich_md

__all__ = ["MarkdownFont"]

logger = logging.getLogger(__name__)

# rich_md paints with its own Roboto; glyphs Roboto lacks (arrows, check marks,
# math signs) fall through to this file, merged into every markdown font.
_FALLBACK: Final = "dejavu/DejaVu-Regular.ttf"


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

    @property
    def fallback_asset(self) -> str:
        """The merge font's path, relative to :attr:`search_dir`."""
        return _FALLBACK

    def apply_to(
        self, options: rich_md.MarkdownOptions, register: Callable[[str], None]
    ) -> None:
        """Register the font dir via ``register``; merge the fallback into ``options``.

        ``register`` is HelloImGui's ``add_assets_search_path``, injected so this
        module needs no imgui-bundle import. A missing file is left out (warned):
        pointing rich_md at it would fail deep in the runner and kill the window.
        """
        if not (self._dir / _FALLBACK).is_file():
            logger.warning(
                "packaged fallback font missing; markdown arrows may render as tofu"
            )
            return
        register(str(self._dir))
        options.font_options.merge_fonts = [_FALLBACK]
