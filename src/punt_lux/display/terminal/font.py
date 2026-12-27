"""The terminal's monospace font: JetBrains Mono, bundled with Lux.

A terminal needs a strictly fixed-width face, and the interface's is
proportional. JetBrains Mono ships in the package, so a terminal looks the same
on every machine. System faces are merged in for the characters it lacks.
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Final

from imgui_bundle import imgui

from punt_lux.display.point_size import PointSize
from punt_lux.display.terminal.fallback_fonts import FallbackFonts

if TYPE_CHECKING:
    from collections.abc import Generator

__all__ = ["TerminalFont"]

logger = logging.getLogger(__name__)

_MONO: Final = (
    Path(__file__).parents[1] / "fonts/jetbrains_mono/JetBrainsMono-Regular.ttf"
)


class TerminalFont:
    """Loads the terminal font into the atlas once, and wears it to draw text."""

    LINE_HEIGHT: ClassVar[float] = 1.32  # ascent plus descent of the face, in ems
    font: ClassVar[imgui.ImFont | None] = None
    # ImGui sizes a face by its line height, and points name its em.
    size: ClassVar[float] = PointSize.TERMINAL.pixels * LINE_HEIGHT

    @classmethod
    def load(cls) -> None:
        """Add the font to ImGui's atlas. Call from the font-loading callback."""
        if not _MONO.exists():
            logger.warning("terminal font not found at %s; using the UI font", _MONO)
            return
        atlas = imgui.get_io().fonts
        cls.font = atlas.add_font_from_file_ttf(str(_MONO), cls.size)
        merged = FallbackFonts(atlas, PointSize.TERMINAL.pixels).merge()
        logger.info("terminal font: %s + %d fallbacks", _MONO.name, merged)

    @classmethod
    @contextmanager
    def worn(cls) -> Generator[None]:
        """Draw what follows in the terminal font, or unchanged when it is missing.

        The interface zoom is divided out: ImGui multiplies every font by it, and
        the terminal keeps its own size. The desktop's scale still applies.
        """
        if cls.font is None:
            yield
            return
        imgui.push_font(cls.font, cls.size / imgui.get_style().font_scale_main)
        try:
            yield
        finally:
            imgui.pop_font()
