"""Typeface -- a typeface a person can choose, and the files it comes from."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["FaceFiles", "FontFile", "Typeface"]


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

    def missing(self) -> tuple[FontFile, ...]:
        """Return the styles this machine lacks."""
        styles = (self.regular, self.bold, self.italic, self.bold_italic)
        return tuple(style for style in styles if not style.is_installed)

    def installed(self) -> FaceFiles:
        """Return the styles with each missing file replaced by its nearest style."""
        bold = self.bold.otherwise(self.regular)
        return FaceFiles(
            self.regular,
            bold,
            self.italic.otherwise(self.regular),
            self.bold_italic.otherwise(bold),
        )


class Typeface(ABC):
    """A typeface the person can choose: its name, its title and its files.

    A face can come from any of several families: the first with all four styles,
    else the first installed.
    """

    _name: str
    _title: str
    _families: tuple[FaceFiles, ...]
    _absence: str
    __slots__ = ("_absence", "_families", "_name", "_title")

    def __new__(
        cls,
        name: str,
        title: str,
        families: tuple[FaceFiles, ...],
        absence: str = "is not installed on this machine",
    ) -> Self:
        """Offer ``families``; ``absence`` says after the title why none is here."""
        self = super().__new__(cls)
        self._name = name
        self._title = title
        self._families = families
        self._absence = absence
        return self

    @classmethod
    @abstractmethod
    def offered(cls) -> tuple[Self, ...]:
        """Return the faces of this kind a person can choose, the default first."""

    @classmethod
    def named(cls, name: str) -> Self:
        """Return the face on offer called ``name``, installed or not.

        Raises:
            ValueError: no face on offer has that name.
        """
        for face in cls.offered():
            if face.name == name:
                return face
        msg = f"no typeface on offer is called {name!r}"
        raise ValueError(msg)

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
        """The four styles of the family to draw with, some perhaps missing.

        Raises:
            FileNotFoundError: this machine has none of its families.
        """
        installed = [files for files in self._families if files.regular.is_installed]
        if not installed:
            msg = f"{self._title} {self._absence}"
            raise FileNotFoundError(msg)
        return min(installed, key=lambda files: bool(files.missing()))
