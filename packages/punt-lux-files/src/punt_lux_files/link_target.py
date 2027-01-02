"""Where a link in a document leads."""

from __future__ import annotations

import posixpath
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final, Self
from urllib.parse import unquote

from punt_lux.kernel.read_refusal import ReadRefusalError
from punt_lux.kernel.rooted_files import RootedFile, RootedFiles

from .folder_tree import FolderTree
from .open_refused import OpenRefusedError
from .screen_text import ScreenText

__all__ = ["LinkTarget"]

_SCHEME: Final = re.compile(r"([a-z][a-z0-9+.-]*):", re.IGNORECASE)
_READ_AS_PATHS: Final = frozenset({"file", "http", "https"})
# What a link that is really an address comes to when it is read as a path.
_NO_SUCH_PATH: Final = frozenset({"missing", "outside", "unreadable"})


@dataclass(frozen=True, slots=True)
class LinkTarget:
    """A path from the root, whether it names a folder, and a heading in it."""

    path: str
    is_folder: bool
    heading: str = ""  # the slug a link's ``#`` names; empty: none

    @classmethod
    def from_link(cls, root: Path, document: str, href: str) -> Self:
        """Resolve ``href`` as written in ``document``, a path from ``root``.

        Raises:
            OpenRefusedError: the link may not be followed.
        """
        files = RootedFiles(root, hidden=False, base=posixpath.dirname(document))
        # A file may be named like an address, so it is looked for first.
        is_address = cls._is_address(files, href)
        try:
            target = cls._found(root, lambda: files.linked(href), href)
        except OpenRefusedError as refusal:
            if is_address and refusal.reason in _NO_SUCH_PATH:
                raise OpenRefusedError.unsupported_link() from refusal
            raise
        if is_address and not (root / target.path).exists():
            raise OpenRefusedError.unsupported_link()
        return replace(target, heading=unquote(href.partition("#")[2]))

    @classmethod
    def from_path(cls, root: Path, path: str, *, hidden: bool = False) -> Self:
        """Resolve ``path``, a name chosen in the tree of ``root``.

        A link to a folder leads to the folder itself, which the tree can open.

        Raises:
            OpenRefusedError: the name may not be opened.
        """
        files = RootedFiles(root, hidden=hidden)
        return cls._found(root, lambda: files.named(path), path)

    def readme(self, root: Path) -> Self:
        """Return the README of this folder, looked for on disk.

        For a folder the tree leaves out. The README is judged as a link written
        in the folder would be.

        Raises:
            OpenRefusedError: there is none, or it may not be opened.
        """
        try:
            entries = (root / self.path).iterdir()
            names = [entry.name for entry in entries if entry.is_file()]
        except OSError as error:
            worded = ReadRefusalError.from_os(error, self.path)
            raise OpenRefusedError.from_read(worded) from error
        if not (name := FolderTree.readme_among(names)):
            raise OpenRefusedError.no_readme()
        files = RootedFiles(root, hidden=False, base=self.path)
        return self._found(root, lambda: files.named(name), name)

    @staticmethod
    def _is_address(files: RootedFiles, href: str) -> bool:
        """Report whether ``href`` starts with a scheme that is not read as a path.

        In ``README.md:12`` a file stands before the colon, so that is no scheme.
        """
        scheme = _SCHEME.match(href)
        if scheme is None or scheme[1].lower() in _READ_AS_PATHS:
            return False
        try:
            return not files.named(scheme[1]).path.is_file()
        except (ReadRefusalError, OSError):  # hidden, outside or unreadable
            return True

    @classmethod
    def _found(cls, root: Path, find: Callable[[], RootedFile], name: str) -> Self:
        try:
            found = find()
            is_folder = found.path.is_dir()
            if is_folder:
                found.require_folder()
        except ReadRefusalError as refusal:
            raise OpenRefusedError.below(root, refusal) from refusal
        except OSError as error:  # an unreadable parent folder
            worded = ReadRefusalError.from_os(error, name)
            raise OpenRefusedError.from_read(worded) from error
        path = found.path.relative_to(root.resolve()).as_posix()
        # A link with a plain name may lead to one that is not.
        if not ScreenText(path).is_sendable:
            raise OpenRefusedError.unsendable_name()
        return cls("" if path == "." else path, is_folder)
