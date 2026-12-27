"""SystemMonospace -- the fixed-width face this machine calls its own."""

from __future__ import annotations

import functools
import logging
import platform
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Self, final

from punt_lux.display.typeface import FaceFiles, FontFile

__all__ = ["ListedFont", "SystemMonospace"]

logger = logging.getLogger(__name__)


@final
@dataclass(frozen=True, slots=True)
class ListedFont:
    """One font fontconfig lists: its family, how heavy and slanted, and its file."""

    family: str
    weight: float  # fontconfig's: 80 is regular, 200 bold
    is_slanted: bool
    file: FontFile

    _BOLD: ClassVar[float] = 200.0
    _SEMIBOLD: ClassVar[float] = 180.0

    @classmethod
    def from_line(cls, line: str) -> Self:
        """Read one line of the list.

        Raises:
            ValueError: ``line`` does not describe one font.
        """
        family, weight, slant, index, path = line.split("\t")
        file = FontFile(Path(path), int(index))
        return cls(family, float(weight), is_slanted=int(slant) > 0, file=file)

    def styled(self, listed: list[Self], *, bold: bool, slanted: bool) -> Self:
        """Return the font of this family in another style, or this one.

        ``listed`` is best first, so the first of equally bold fonts is taken.
        """
        family = [
            font
            for font in listed
            if font.family == self.family
            and font.is_slanted == slanted
            and (font.weight >= self._SEMIBOLD if bold else font.weight == self.weight)
        ]
        return min(family, key=lambda font: abs(font.weight - self._BOLD), default=self)


@final
@dataclass(frozen=True, slots=True)
class SystemMonospace:
    """The system's fixed-width face: Menlo, or what fontconfig says."""

    families: tuple[FaceFiles, ...]  # one, or none when it could not be found
    absence: str = "is not installed on this machine"  # read after the title

    # The collection holds regular, bold, italic and bold italic, in that order.
    _MENLO: ClassVar[Path] = Path("/System/Library/Fonts/Menlo.ttc")
    _PATIENCE: ClassVar[float] = 5.0  # seconds; a first run may build a cache
    _RETRY: ClassVar[str] = "`lux display restart` tries again"

    @classmethod
    @functools.cache
    def found(cls) -> Self:
        """Return the face, or why this machine names none.

        Asked once: a menu reads it on every frame it is open, and fontconfig
        answers from another process.
        """
        if platform.system() == "Darwin":
            menlo = (FontFile(cls._MENLO, index) for index in range(4))
            return cls((FaceFiles(*menlo),))
        try:
            return cls((cls.first_of(cls._list()),))
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            logger.warning("fontconfig names no monospace font: %s", error)
            return cls((), f"could not be found: {cls._why(error)}")

    @classmethod
    def _why(cls, error: Exception) -> str:
        """Say what went wrong with the lookup, and what a person can do."""
        match error:
            case FileNotFoundError():
                return (
                    "/usr/bin/fc-match is missing; install fontconfig, then run"
                    " `lux display restart`"
                )
            case subprocess.TimeoutExpired():
                return f"fc-match did not answer in {cls._PATIENCE:g} s; {cls._RETRY}"
            case subprocess.CalledProcessError(returncode=status):
                return f"fc-match failed with exit status {status}; {cls._RETRY}"
            case OSError(strerror=problem):
                return f"fc-match could not be run: {problem}; {cls._RETRY}"
            case _:
                return "fc-match named no font Lux can use"

    @staticmethod
    def first_of(lines: str) -> FaceFiles:
        """Return the four styles of the first family in fontconfig's list.

        A style the family lacks is given its nearest one, which is the same file.

        Raises:
            ValueError: the list is empty, or not one.
        """
        listed = [ListedFont.from_line(line) for line in lines.splitlines()]
        if not listed:
            msg = "no font is installed"
            raise ValueError(msg)
        regular = listed[0]
        bold = regular.styled(listed, bold=True, slanted=False)
        italic = regular.styled(listed, bold=False, slanted=True)
        both = regular.styled(listed, bold=True, slanted=True)
        if both is regular:
            both = italic if bold is regular else bold
        return FaceFiles(regular.file, bold.file, italic.file, both.file)

    @classmethod
    def _list(cls) -> str:
        """Return the fonts fontconfig would use for "monospace", best first."""
        listed = subprocess.run(
            [
                "/usr/bin/fc-match",
                "--all",
                "--format=%{family[0]}\t%{weight}\t%{slant}\t%{index}\t%{file}\n",
                # A variable font's file alone does not say how bold to draw it.
                "monospace:scalable=true:variable=false",
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=cls._PATIENCE,
        )
        return listed.stdout
