"""FallbackFonts -- faces for the characters a terminal face lacks."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Self, final

from imgui_bundle import imgui

from punt_lux.display.font_atlas import FontAtlas, FontRejectedError

__all__ = ["FallbackFace", "FallbackFonts"]

logger = logging.getLogger(__name__)

# imgui_freetype.h. Bitmap also sizes a face by its em instead of its line
# height, so every face is drawn at the size of the text beside it.
_FREETYPE_BOLD = 1 << 5  # thickens a glyph
_FREETYPE_LOAD_COLOR = 1 << 8
_FREETYPE_BITMAP = 1 << 9


@final
@dataclass(frozen=True, slots=True)
class FallbackFace:
    """One font file, and how its glyphs are drawn."""

    path: str
    is_color: bool = False
    scale: float = 1.0  # of the em, for a face that draws small
    is_bundled: bool = False  # ships with Lux, instead of with the system

    def is_expected(self) -> bool:
        """Return whether the file should load, so that a failure is worth a warning.

        No machine has every system face. A bundled one is missing only from a
        broken install.
        """
        return self.is_bundled or Path(self.path).exists()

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
    """Merges the bundled faces and the installed ones into each terminal face.

    The files are large, one of them 190 MB, so each is read once and its bytes
    are shared by every face it is merged into.

    The system paths cover macOS and Linux. ImGui draws a character from the first
    face that has it, so the order matters.
    """

    _SHIPPED: ClassVar[Path] = Path(__file__).parents[1] / "fonts"
    ICONS: ClassVar[Path] = _SHIPPED / "nerd_symbols/SymbolsNerdFontMono-Regular.ttf"
    EMOJI: ClassVar[Path] = _SHIPPED / "twemoji/Twemoji.Mozilla.ttf"
    FACES: ClassVar[tuple[FallbackFace, ...]] = (
        # Before the system faces, some of which draw glyphs of their own at the
        # private-use characters the icons have.
        FallbackFace(str(ICONS), is_bundled=True),
        # Before the faces that draw some emoji in one colour. It holds only the
        # characters that are emoji by default, so a heart or an arrow stays text.
        FallbackFace(str(EMOJI), is_color=True, is_bundled=True),
        # Before the CJK face, whose Greek and Cyrillic are a full em wide.
        FallbackFace("/System/Library/Fonts/Menlo.ttc"),  # mono symbols
        FallbackFace("/System/Library/Fonts/Hiragino Sans GB.ttc"),  # Chinese, kana
        FallbackFace("/System/Library/Fonts/AppleSDGothicNeo.ttc"),  # Hangul
        FallbackFace("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
        # Symbols the faces above lack (U+23BF, U+23F5, U+29C9).
        FallbackFace("/System/Library/Fonts/Apple Symbols.ttf", scale=1.3),
        FallbackFace("/System/Library/Fonts/Supplemental/STIXTwoMath.otf"),
        FallbackFace("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"),
        FallbackFace(
            "/usr/share/fonts/truetype/liberation2/LiberationMono-Regular.ttf"
        ),
        FallbackFace("/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf"),
        FallbackFace("/usr/share/fonts/truetype/noto/NotoSansMono-Regular.ttf"),
        # Symbols few Linux machines have a face for. Before the CJK face, whose
        # arrows and shapes are a full em wide.
        FallbackFace(
            str(_SHIPPED / "noto_symbols/NotoSansSymbols2-Regular.ttf"), is_bundled=True
        ),
        FallbackFace(
            str(_SHIPPED / "noto_symbols/NotoSansSymbols-Regular.ttf"), is_bundled=True
        ),
        FallbackFace(
            str(_SHIPPED / "noto_math/NotoSansMath-Regular.ttf"), is_bundled=True
        ),
        FallbackFace("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    )

    _atlas: FontAtlas
    _em: float
    _unread: tuple[FallbackFace, ...]
    _read: list[imgui.ImFontConfig]
    __slots__ = ("_atlas", "_em", "_read", "_unread")

    def __new__(cls, atlas: FontAtlas, em: float) -> Self:
        """Merge into the faces of ``atlas``, drawn at ``em`` pixels to the em."""
        self = super().__new__(cls)
        self._atlas = atlas
        self._em = em
        self._unread = tuple(face for face in cls.FACES if face.is_expected())
        self._read = []
        return self

    def merge(self, *, bold: bool) -> int:
        """Merge every installed face into the last one added; return how many.

        The faces have no bold of their own here, so ``bold`` thickens them. The
        first face added is the regular one, and it reads the files.
        """
        self._merge_read(bold=bold)
        self._merge_files()
        return len(self._read)

    def _merge_read(self, *, bold: bool) -> None:
        """Merge the bytes already read into the last face added."""
        for config in self._read:
            flags = config.font_loader_flags
            config.font_loader_flags = flags | _FREETYPE_BOLD if bold else flags
            self._atlas.add_read(config)
            config.font_loader_flags = flags

    def _merge_files(self) -> None:
        """Merge the files not read yet, leaving out those that cannot be loaded."""
        unread, self._unread = self._unread, ()
        for face in unread:
            try:
                self._read.append(self._from_file(face))
            except FontRejectedError as error:
                logger.warning("terminal fallback font skipped: %s", error)

    def _from_file(self, face: FallbackFace) -> imgui.ImFontConfig:
        """Merge ``face`` from its file; return how to merge the same bytes again."""
        config = face.config()
        size = self._em * face.scale
        font = self._atlas.add_file(face.path, size, config)
        source = font.sources[len(font.sources) - 1]
        config.size_pixels = size
        config.font_data = source.font_data
        config.font_data_size = source.font_data_size
        config.font_data_owned_by_atlas = False  # the first face frees them
        return config
