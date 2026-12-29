"""A named path: the folder it is browsed in, and how its window came up."""

from __future__ import annotations

import os
import stat
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from itertools import chain
from pathlib import Path
from typing import Self

from punt_lux.kernel.read_refusal import ReadRefusalError

from .folder_tree import FolderTree
from .open_refused import OpenRefusedError
from .screen_text import ScreenText

__all__ = ["Arrival", "OpenTarget"]


@dataclass(frozen=True, slots=True)
class OpenTarget:
    """A root to browse, and the file or folder in it that was named.

    A path in a git checkout or linked worktree is browsed from the checkout,
    unless it is a folder the checkout's tree leaves out, such as a hidden,
    ignored or empty one. Any other folder is its own root, and a file's root
    is its folder.
    """

    root: Path
    path: str  # from the root; empty for the root itself
    is_folder: bool
    heading: str = ""  # the slug written after ``#``; empty: none

    @property
    def full(self) -> Path:
        """Return the named file or folder."""
        return self.root / self.path

    @classmethod
    def of(cls, asked: str) -> Self:
        """Look up ``asked``, a full path or one starting with ``~``.

        It may end in ``#`` and a heading's slug.

        Raises:
            OpenRefusedError: it is missing, unreadable, in the home folder, or
                not a file or folder.
        """
        asked, heading = cls._split(asked)
        heading = str(ScreenText(heading))  # the reply repeats it
        name = str(ScreenText(asked))
        found = cls._found(asked, name)
        is_folder = found.is_dir()
        home = Path.home().resolve()
        cls._require_allowed(found, home)
        folder = found if is_folder else found.parent
        root = next(cls._checkouts(folder, home), folder)
        path = found.relative_to(root).as_posix()
        path = "" if path == "." else path
        return cls(root, path, is_folder, heading)._as_listed()

    @staticmethod
    def _require_allowed(found: Path, home: Path) -> None:
        """Refuse the home folder, its files, and a path no reply can carry."""
        in_home = not found.is_dir() and found.parent == home
        if home.is_relative_to(found) or in_home:
            raise OpenRefusedError.home_folder()
        full = ScreenText(str(found))
        if not full.is_sendable or full.rewrites:  # it is printed as it is
            raise OpenRefusedError.unsendable_name()

    def _as_listed(self) -> Self:
        """Return a folder the tree of ``root`` leaves out as a root of its own."""
        if not (self.is_folder and self.path):
            return self
        if FolderTree.of(self.root).lists(self.path):
            return self
        return type(self)(self.full, "", self.is_folder)

    @classmethod
    def _split(cls, asked: str) -> tuple[str, str]:
        """Return the path and heading; a name that holds ``#`` stays whole."""
        path, mark, heading = asked.rpartition("#")
        is_heading = bool(mark) and not cls._is_there(asked) and cls._is_there(path)
        return (path, heading) if is_heading else (asked, "")

    @staticmethod
    def _is_there(asked: str) -> bool:
        try:
            return Path(asked).expanduser().exists()
        except (OSError, RuntimeError, ValueError):  # the lookup words why
            return False

    @staticmethod
    def _found(asked: str, name: str) -> Path:
        """Return the real file or folder ``asked`` names, once it can be read."""
        try:
            path = Path(asked).expanduser()
            if not path.is_absolute():
                refusal = ReadRefusalError.unreadable(f"{name} is not a full path")
                raise OpenRefusedError.from_read(refusal)
            found = path.resolve(strict=True)
            mode = found.stat().st_mode
            if not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
                raise OpenRefusedError.from_read(ReadRefusalError.not_file(name))
            needed = os.R_OK | os.X_OK if stat.S_ISDIR(mode) else os.R_OK
            if not os.access(found, needed):
                raise PermissionError(found)
        except OSError as error:
            worded = ReadRefusalError.from_os(error, name)
            raise OpenRefusedError.from_read(worded) from error
        except (RuntimeError, ValueError) as error:  # no such user, or a bad name
            worded = ReadRefusalError.missing(name)
            raise OpenRefusedError.from_read(worded) from error
        return found

    @staticmethod
    def _checkouts(folder: Path, home: Path) -> Iterator[Path]:
        """Yield the checkouts holding ``folder``, nearest first.

        One that holds the home folder, such as a dotfiles checkout, is not used.
        """
        for candidate in chain((folder,), folder.parents):
            if home.is_relative_to(candidate):
                return
            if os.path.lexists(candidate / ".git"):
                yield candidate


@dataclass(frozen=True, slots=True)
class Arrival:
    """How the window came up for the file or folder that was named."""

    heading: str = ""  # the slug the page was asked to start at; empty: none
    not_shown: str = ""  # why a notice stands in place of the file; empty: shown

    def reply(self, full: Path) -> dict[str, str]:
        """Return the reply to a request to open ``full``."""
        return {"path": str(full), **asdict(self)}
