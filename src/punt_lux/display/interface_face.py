"""The typefaces the interface can be drawn in, and the files each comes from."""

from __future__ import annotations

import platform
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Self, final

__all__ = ["FaceFiles", "FontFile", "InterfaceFace"]

_PACKAGED = Path(__file__).parent / "fonts" / "inter"
_MACOS = Path("/System/Library/Fonts")
_LINUX = Path("/usr/share/fonts")


@dataclass(frozen=True, slots=True)
class FontFile:
    """One style of a typeface: a file, and which face in it.

    ``index`` is FreeType's: the low 16 bits pick a face of a collection, the
    high 16 bits a named instance of a variable font. ``enlarge`` is for a face
    with a tall line: ImGui's size is the line's height, so its letters come out
    smaller than Inter's at the same size.
    """

    path: Path
    index: int = 0
    enlarge: float = 1.0

    @classmethod
    def instance(cls, path: Path, number: int) -> Self:
        """Return the named instance ``number``, from 1, of a variable font."""
        return cls(path, number << 16)

    @property
    def is_installed(self) -> bool:
        """Whether this machine has the file."""
        return self.path.is_file()

    def otherwise(self, stand_in: FontFile) -> FontFile:
        """Return this file, or ``stand_in`` when this machine lacks it."""
        return self if self.is_installed else stand_in


@dataclass(frozen=True, slots=True)
class FaceFiles:
    """The four styles of one typeface."""

    regular: FontFile
    bold: FontFile
    italic: FontFile
    bold_italic: FontFile

    @classmethod
    def in_directory(cls, directory: Path, *names: str, enlarge: float = 1.0) -> Self:
        """Return the styles in ``directory``: regular, bold, italic, bold italic."""
        return cls(*(FontFile(directory / name, enlarge=enlarge) for name in names))

    def installed(self) -> FaceFiles:
        """Return the styles with each missing file replaced by its nearest style."""
        bold = self.bold.otherwise(self.regular)
        return FaceFiles(
            self.regular,
            bold,
            self.italic.otherwise(self.regular),
            self.bold_italic.otherwise(bold),
        )


@final
class InterfaceFace:
    """A typeface the person can choose: its name, its title and its files.

    A face can come from any of several families; the first one installed is it.
    """

    _name: str
    _title: str
    _families: tuple[FaceFiles, ...]
    __slots__ = ("_families", "_name", "_title")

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

    def __new__(cls, name: str, title: str, families: tuple[FaceFiles, ...]) -> Self:
        self = super().__new__(cls)
        self._name = name
        self._title = title
        self._families = families
        return self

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

    @classmethod
    def nearest(cls, name: str) -> Self:
        """Return the face called ``name``, or one installed when it is not."""
        faces = cls.offered()
        installed = [face for face in faces if face.is_installed]
        [asked] = [face for face in faces if face.name == name]
        return asked if asked in installed else next(iter(installed), asked)

    @property
    def name(self) -> str:
        """The name the settings file gives it."""
        return self._name

    @property
    def title(self) -> str:
        """The name a person reads in the menu."""
        return self._title

    @property
    def is_installed(self) -> bool:
        """Whether this machine has any of its families."""
        return any(files.regular.is_installed for files in self._families)

    @property
    def files(self) -> FaceFiles:
        """The four styles to draw with.

        Raises:
            FileNotFoundError: this machine has none of its families.
        """
        for files in self._families:
            if files.regular.is_installed:
                return files.installed()
        msg = f"no font file for {self._title} on this machine"
        raise FileNotFoundError(msg)

    @staticmethod
    def _inter() -> FaceFiles:
        return FaceFiles.in_directory(
            _PACKAGED,
            "Inter-Regular.ttf",
            "Inter-Bold.ttf",
            "Inter-RegularItalic.ttf",
            "Inter-BoldItalic.ttf",
        )
