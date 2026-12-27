"""The fonts Lux ships for markdown, and how rich_md is pointed at them."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, ClassVar, Final, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    import imgui_bundle

__all__ = ["PackagedFonts"]

logger = logging.getLogger(__name__)

_BASE: Final = "inter/Inter"


@final
class PackagedFonts:
    """Inter's four faces and the DejaVu symbol fallback, under one directory.

    rich_md reads ``<base>-Regular.ttf``, ``-Bold``, ``-RegularItalic`` and
    ``-BoldItalic`` from its asset search path: the interface's Inter, so a frame
    mixing text and markdown shows one face. Glyphs Inter lacks (arrows, check
    marks, math signs) fall through to DejaVu, merged into every markdown font.
    A missing file is left out with a warning: pointing rich_md at it would fail
    deep in the runner and kill the window.
    """

    REGULAR: ClassVar[str] = "inter/Inter-Regular.ttf"
    FALLBACK: ClassVar[str] = "dejavu/DejaVu-Regular.ttf"

    _dir: Path
    __slots__ = ("_dir",)

    def __new__(cls, directory: Path) -> Self:
        self = super().__new__(cls)
        self._dir = directory
        return self

    def wire(
        self,
        font: imgui_bundle.rich_md.MarkdownFontOptions,
        register: Callable[[str], None],
    ) -> None:
        """Register the directory and point ``font`` at the faces that exist."""
        if self._packaged():
            register(str(self._dir))
        if self._has(self.REGULAR, "markdown keeps rich_md's own face"):
            font.font_base_path = _BASE
        if self._has(self.FALLBACK, "markdown arrows may render as tofu"):
            font.merge_fonts = [self.FALLBACK]

    def _packaged(self) -> bool:
        return any(
            (self._dir / asset).is_file() for asset in (self.REGULAR, self.FALLBACK)
        )

    def _has(self, asset: str, consequence: str) -> bool:
        if (self._dir / asset).is_file():
            return True
        logger.warning("packaged font %s missing; %s", asset, consequence)
        return False
