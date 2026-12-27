"""TerminalFace -- the typefaces a terminal can be drawn in."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Self, final

import imgui_bundle
from imgui_bundle import imgui

from punt_lux.display.terminal.face_metrics import FaceMetrics
from punt_lux.display.terminal.system_monospace import SystemMonospace
from punt_lux.display.typeface import FaceFiles, FontFile, Typeface

__all__ = ["FaceStyle", "TerminalFace"]

_PACKAGED = Path(__file__).parents[1] / "fonts" / "jetbrains_mono"
_IMGUI_BUNDLE = Path(imgui_bundle.__path__[0]) / "assets" / "fonts"

_FREETYPE_OBLIQUE = 1 << 6  # imgui_freetype.h: slants a glyph


@final
@dataclass(frozen=True, slots=True)
class FaceStyle:
    """One style of a terminal face, made from the upright when it has no file.

    FreeType can thicken a glyph too, but then it also advances further than a
    cell. Text struck twice, the second time a little further along, does not.
    """

    file: FontFile
    is_slanted: bool = False  # by Lux: the file is upright
    is_struck_twice: bool = False  # by Lux: the file is a light one

    # Half of how far a slanted capital leans, so it leans about its middle.
    _SLANT_SHIFT: ClassVar[float] = -0.07  # ems

    def config(self, em: float) -> imgui.ImFontConfig:
        """Return how ImGui adds this style at ``em`` pixels to the em."""
        config = imgui.ImFontConfig()
        config.font_no = self.file.index
        if self.is_slanted:
            config.font_loader_flags = _FREETYPE_OBLIQUE
            config.glyph_offset = imgui.ImVec2(self._SLANT_SHIFT * em, 0.0)
        return config


@final
class TerminalFace(Typeface):
    """A fixed-width typeface on offer for terminals."""

    __slots__ = ()

    _JETBRAINS_MONO: ClassVar[FaceFiles] = FaceFiles.in_directory(
        _PACKAGED,
        "JetBrainsMono-Regular.ttf",
        "JetBrainsMono-Bold.ttf",
        "JetBrainsMono-Italic.ttf",
        "JetBrainsMono-BoldItalic.ttf",
    )
    # The only style imgui-bundle ships.
    _INCONSOLATA: ClassVar[FaceFiles] = FaceFiles.in_directory(
        _IMGUI_BUNDLE, *["Inconsolata-Medium.ttf"] * 4
    )
    # Ems, of JetBrains Mono: capitals this tall need no scaling.
    _CAPITAL: ClassVar[float] = 0.73

    @classmethod
    def offered(cls) -> tuple[Self, ...]:
        """Return the faces a person can choose, the default first."""
        system = SystemMonospace.found()
        return (
            cls("jetbrains_mono", "JetBrains Mono", (cls._JETBRAINS_MONO,)),
            cls("inconsolata", "Inconsolata", (cls._INCONSOLATA,)),
            cls("system", "System monospace", system.families, system.absence),
        )

    @property
    def styles(self) -> dict[tuple[bool, bool], FaceStyle]:
        """The styles, by whether text is bold and whether it is italic.

        A style whose file is that of a lighter or an upright one is made from it.

        Raises:
            FileNotFoundError: this machine does not have the face.
        """
        files = self.files.installed()
        uprights = (files.regular, files.bold)
        lights = (files.regular, files.italic)
        return {
            (False, False): FaceStyle(files.regular),
            (True, False): FaceStyle(files.bold, is_struck_twice=files.bold in lights),
            (False, True): FaceStyle(files.italic, is_slanted=files.italic in uprights),
            (True, True): FaceStyle(
                files.bold_italic,
                is_slanted=files.bold_italic in uprights,
                is_struck_twice=files.bold_italic in lights,
            ),
        }

    def line_height(self) -> float:
        """Return the height ImGui is asked for, in ems of the size chosen.

        ImGui sizes a face by its line, so a face with a taller line would draw
        smaller letters. A face with low capitals is enlarged as well: the same
        points look nearly the same size in every face.

        Raises:
            FileNotFoundError: this machine does not have the face.
            FontRejectedError: one of its files is not a font.
        """
        regular, *_others = [
            FaceMetrics.of(style.file) for style in self.styles.values()
        ]
        enlarge = self._CAPITAL / regular.capital if regular.capital > 0.0 else 1.0
        return regular.line * enlarge
