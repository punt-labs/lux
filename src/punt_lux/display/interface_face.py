"""InterfaceFace -- the typefaces the interface can be drawn in."""

from __future__ import annotations

import platform
from pathlib import Path
from typing import ClassVar, Self, final

from punt_lux.display.typeface import FaceFiles, FontFile, Typeface

__all__ = ["InterfaceFace"]

_PACKAGED = Path(__file__).parent / "fonts" / "inter"
_MACOS = Path("/System/Library/Fonts")
_LINUX = Path("/usr/share/fonts")


@final
class InterfaceFace(Typeface):
    """A typeface on offer for the interface."""

    __slots__ = ()

    # macOS's own interface font, then the one it used before.
    _SYSTEM_MACOS: ClassVar[tuple[FaceFiles, ...]] = (
        FaceFiles(
            FontFile(_MACOS / "SFNS.ttf"),
            FontFile.instance(_MACOS / "SFNS.ttf", 7),
            FontFile(_MACOS / "SFNSItalic.ttf"),
            FontFile.instance(_MACOS / "SFNSItalic.ttf", 7),
        ),
        FaceFiles(*(FontFile(_MACOS / "HelveticaNeue.ttc", i) for i in range(4))),
    )
    _DEJAVU: ClassVar[tuple[str, ...]] = (
        "DejaVuSans.ttf",
        "DejaVuSans-Bold.ttf",
        "DejaVuSans-Oblique.ttf",
        "DejaVuSans-BoldOblique.ttf",
    )
    _NOTO: ClassVar[tuple[str, ...]] = (
        "NotoSans-Regular.ttf",
        "NotoSans-Bold.ttf",
        "NotoSans-Italic.ttf",
        "NotoSans-BoldItalic.ttf",
    )
    # Its line is 1.36 em, against Inter's 1.21, and its capitals lower.
    _NOTO_ENLARGE: ClassVar[float] = 1.15
    _SYSTEM_LINUX: ClassVar[tuple[FaceFiles, ...]] = (
        FaceFiles.in_directory(_LINUX / "truetype" / "dejavu", *_DEJAVU),
        FaceFiles.in_directory(_LINUX / "TTF", *_DEJAVU),
        FaceFiles.in_directory(_LINUX / "dejavu-sans-fonts", *_DEJAVU),
        FaceFiles.in_directory(
            _LINUX / "truetype" / "noto", *_NOTO, enlarge=_NOTO_ENLARGE
        ),
        FaceFiles.in_directory(_LINUX / "noto", *_NOTO, enlarge=_NOTO_ENLARGE),
    )

    @classmethod
    def offered(cls) -> tuple[Self, ...]:
        """Return the faces a person can choose, the default first."""
        is_mac = platform.system() == "Darwin"
        return (
            cls("inter", "Inter", (cls._inter(),)),
            cls(
                "system",
                "System sans",
                cls._SYSTEM_MACOS if is_mac else cls._SYSTEM_LINUX,
            ),
        )

    @staticmethod
    def _inter() -> FaceFiles:
        return FaceFiles.in_directory(
            _PACKAGED,
            "Inter-Regular.ttf",
            "Inter-Bold.ttf",
            "Inter-RegularItalic.ttf",
            "Inter-BoldItalic.ttf",
        )
