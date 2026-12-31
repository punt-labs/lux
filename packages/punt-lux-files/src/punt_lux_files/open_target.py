"""A named path: the folder it is browsed in, and how its window came up."""

from __future__ import annotations

import os
import re
import stat
from collections.abc import Iterator
from dataclasses import asdict, dataclass, replace
from itertools import chain
from pathlib import Path
from typing import TYPE_CHECKING, Final, Self

from punt_lux.kernel.read_refusal import ReadRefusalError

from .folder_tree import FolderTree
from .open_refused import OpenRefusedError
from .screen_text import ScreenText

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.markdown_option_groups import MarkdownDocument

__all__ = ["STAY", "Arrival", "Landing", "OpenTarget"]

# A line, or a line and a column, after the path, with the colon that grep and
# compilers print after either; the shorter reading comes first.
_LINES: Final = (
    re.compile(r"(.+):([0-9]+):?", re.DOTALL),
    re.compile(r"(.+):([0-9]+):[0-9]+:?", re.DOTALL),
)
_PAST_ANY_END: Final = 10**9  # what a longer number is read as
# No heading is spelled this way, so a document asked for it goes to its top.
_TOP: Final = "#"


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
    line: int = 0  # written after ``:``, counted from 1; 0: none

    @property
    def full(self) -> Path:
        """Return the named file or folder."""
        return self.root / self.path

    @classmethod
    def of(cls, asked: str) -> Self:
        """Look up ``asked``, a full path or one starting with ``~``.

        It may end in ``#`` and a heading's slug, or in ``:`` and a line
        number, with or without ``:`` and a column, which is not used.

        Raises:
            OpenRefusedError: it is missing, unreadable, in the home folder, or
                not a file or folder.
        """
        # A line on the whole name wins over a heading on a shorter one.
        heading = ""
        asked, line = cls._split_line(asked)
        if not line:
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
        return cls(root, path, is_folder, heading, line)._as_listed()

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
        return type(self)(self.full, "", self.is_folder, line=self.line)

    @classmethod
    def _split(cls, asked: str) -> tuple[str, str]:
        """Return the path and heading; a name that holds ``#`` stays whole."""
        path, mark, heading = asked.rpartition("#")
        is_heading = bool(mark) and not cls._is_there(asked) and cls._is_there(path)
        return (path, heading) if is_heading else (asked, "")

    @classmethod
    def _split_line(cls, asked: str) -> tuple[str, int]:
        """Return the path and line, 0 for none; a name that is there stays whole.

        ``path:12:5`` is line 12, unless ``path:12`` is itself a file.
        """
        if not cls._is_there(asked):
            for pattern in _LINES:
                found = pattern.fullmatch(asked)
                if found is not None and cls._is_there(found[1]):
                    return found[1], cls._counted(found[2])
        return asked, 0

    @staticmethod
    def _counted(number: str) -> int:
        """Return the line ``number`` names; 0 is the first line."""
        digits = number.lstrip("0")
        return _PAST_ANY_END if len(digits) > 9 else int(digits or "1")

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
class Landing:
    """A heading of a document, or a line of a file; neither leaves it where it is."""

    heading: str = ""  # the slug; empty: none
    line: int = 0  # counted from 1; 0: none
    no_heading: bool = False  # a line was asked for and no heading is above it

    def onto(
        # None: a listing has no document settings.
        self,
        wire: dict[str, object],
        document: MarkdownDocument | None,
    ) -> dict[str, object]:
        """Return a markdown element's ``wire`` form, asking it to open here.

        ``document`` is None for a source listing, which goes to a line.
        """
        if self == STAY:
            return wire
        if document is None:
            return wire | {"start_line": self.line}
        started = replace(document, start_at=self.heading or _TOP)
        return wire | {"document": started.to_dict()}


STAY: Final = Landing()  # nothing asked for: the page stays where it is


@dataclass(frozen=True, slots=True)
class Arrival:
    """How the window came up for the file or folder that was named."""

    landing: Landing = STAY  # where the page was asked to open
    not_shown: str = ""  # why a notice stands in place of the file; empty: shown

    def reply(self, full: Path) -> dict[str, object]:
        """Return the reply to a request to open ``full``."""
        return {"path": str(full), **asdict(self.landing), "not_shown": self.not_shown}
