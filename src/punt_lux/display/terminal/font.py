"""The terminal's monospace font, with CJK and emoji fallbacks merged in.

A terminal needs a strictly fixed-width font; Lux's UI font (Arial Unicode)
is proportional. Inconsolata ships inside imgui-bundle, so it needs no
download. Fallback fonts are merged into the same ImGui font so CJK, Hangul,
symbols and emoji draw instead of "?" boxes (the base fonts lack
those characters).

System fallbacks cover macOS and Linux; wide glyphs are not scaled to 2 cells.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import ClassVar

import imgui_bundle
from imgui_bundle import imgui

__all__ = ["TerminalFont"]

logger = logging.getLogger(__name__)

SIZE = 15.4  # px before Lux's font_scale_main; 14 px at the 1.1 zoom Lux once applied
_FREETYPE_LOAD_COLOR = 1 << 8  # ImGuiFreeTypeLoaderFlags_LoadColor (imgui_freetype.h)

_MONO = Path(imgui_bundle.__path__[0]) / "assets/fonts/Inconsolata-Medium.ttf"
_FALLBACKS: tuple[tuple[str, bool], ...] = (  # (path, colour glyphs)
    # Before the CJK face, whose Greek and Cyrillic are a full em wide.
    ("/System/Library/Fonts/Menlo.ttc", False),  # mono Greek, Cyrillic, U+276F
    ("/System/Library/Fonts/Hiragino Sans GB.ttc", False),  # Chinese, kana
    ("/System/Library/Fonts/AppleSDGothicNeo.ttc", False),  # Hangul
    ("/System/Library/Fonts/Supplemental/Arial Unicode.ttf", False),  # symbols
    # Symbols the faces above lack (U+23BF, U+23F5, U+29C9); macOS only.
    ("/System/Library/Fonts/Apple Symbols.ttf", False),
    ("/System/Library/Fonts/Supplemental/STIXTwoMath.otf", False),
    ("/System/Library/Fonts/Apple Color Emoji.ttc", True),  # emoji
    ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", False),
    ("/usr/share/fonts/truetype/liberation2/LiberationMono-Regular.ttf", False),
    ("/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf", False),
    ("/usr/share/fonts/truetype/noto/NotoSansMono-Regular.ttf", False),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", False),
    ("/usr/share/fonts/truetype/noto/NotoSansSymbols2-Regular.ttf", False),
    ("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf", True),
)


class TerminalFont:
    """Loads the terminal font into the atlas once; the renderer pushes it."""

    font: ClassVar[imgui.ImFont | None] = None
    size: ClassVar[float] = SIZE

    @classmethod
    def load(cls) -> None:
        """Add the font to ImGui's atlas. Call from the font-loading callback."""
        if not _MONO.exists():
            logger.warning("terminal font not found at %s; using the UI font", _MONO)
            return
        atlas = imgui.get_io().fonts
        cls.font = atlas.add_font_from_file_ttf(str(_MONO), cls.size)
        merged = 0
        for path, color in _FALLBACKS:
            if not Path(path).exists():
                continue
            config = imgui.ImFontConfig()
            config.merge_mode = True
            if color:
                config.font_loader_flags = _FREETYPE_LOAD_COLOR
            atlas.add_font_from_file_ttf(path, cls.size, config)
            merged += 1
        logger.info("terminal font: %s + %d fallbacks", _MONO.name, merged)
