"""FallbackFonts -- system faces for the characters JetBrains Mono lacks."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Self, final

from imgui_bundle import imgui

__all__ = ["FallbackFace", "FallbackFonts"]

# imgui_freetype.h. Bitmap also sizes a face by its em instead of its line
# height, so every face is drawn at the size of the text beside it.
_FREETYPE_LOAD_COLOR = 1 << 8
_FREETYPE_BITMAP = 1 << 9


@final
@dataclass(frozen=True, slots=True)
class FallbackFace:
    """One font file, and how its glyphs are drawn."""

    path: str
    is_color: bool = False
    scale: float = 1.0  # of the em, for a face that draws small

    def config(self) -> imgui.ImFontConfig:
        """Return how ImGui merges this face into the one before it."""
        config = imgui.ImFontConfig()
        config.merge_mode = True
        config.font_loader_flags = (
            _FREETYPE_LOAD_COLOR if self.is_color else _FREETYPE_BITMAP
        )
        return config


@final
class FallbackFonts:
    """Merges the installed fallback faces into a terminal face.

    The paths cover macOS and Linux. ImGui draws a character from the first
    face that has it, so the order matters.
    """

    FACES: ClassVar[tuple[FallbackFace, ...]] = (
        # Before the CJK face, whose Greek and Cyrillic are a full em wide.
        FallbackFace("/System/Library/Fonts/Menlo.ttc"),  # mono symbols
        FallbackFace("/System/Library/Fonts/Hiragino Sans GB.ttc"),  # Chinese, kana
        FallbackFace("/System/Library/Fonts/AppleSDGothicNeo.ttc"),  # Hangul
        FallbackFace("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
        # Symbols the faces above lack (U+23BF, U+23F5, U+29C9); macOS only.
        FallbackFace("/System/Library/Fonts/Apple Symbols.ttf", scale=1.3),
        FallbackFace("/System/Library/Fonts/Supplemental/STIXTwoMath.otf"),
        FallbackFace("/System/Library/Fonts/Apple Color Emoji.ttc", is_color=True),
        FallbackFace("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"),
        FallbackFace(
            "/usr/share/fonts/truetype/liberation2/LiberationMono-Regular.ttf"
        ),
        FallbackFace("/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf"),
        FallbackFace("/usr/share/fonts/truetype/noto/NotoSansMono-Regular.ttf"),
        FallbackFace("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        FallbackFace("/usr/share/fonts/truetype/noto/NotoSansSymbols2-Regular.ttf"),
        FallbackFace(
            "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf", is_color=True
        ),
    )

    _atlas: imgui.ImFontAtlas
    _em: float
    __slots__ = ("_atlas", "_em")

    def __new__(cls, atlas: imgui.ImFontAtlas, em: float) -> Self:
        """Merge into the faces of ``atlas``, drawn at ``em`` pixels to the em."""
        self = super().__new__(cls)
        self._atlas = atlas
        self._em = em
        return self

    def merge(self) -> int:
        """Merge every installed face into the last one added; return how many."""
        installed = [face for face in self.FACES if Path(face.path).exists()]
        for face in installed:
            self._atlas.add_font_from_file_ttf(
                face.path, self._em * face.scale, face.config()
            )
        return len(installed)
