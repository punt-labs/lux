"""Where a link in a document leads."""

from __future__ import annotations

import posixpath
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Self

from punt_lux.kernel.read_refusal import ReadRefusalError
from punt_lux.kernel.rooted_files import RootedFile, RootedFiles

from .open_refused import OpenRefusedError

__all__ = ["LinkTarget"]

_SCHEME: Final = re.compile(r"([a-z][a-z0-9+.-]*):", re.IGNORECASE)
_READ_AS_PATHS: Final = frozenset({"file", "http", "https"})
# What a link that is really an address comes to when it is read as a path.
_NO_SUCH_PATH: Final = frozenset({"missing", "outside", "unreadable"})


@dataclass(frozen=True, slots=True)
class LinkTarget:
    """A path from the root, and whether it names a folder."""

    path: str
    is_folder: bool

    @classmethod
    def from_link(cls, root: Path, document: str, href: str) -> Self:
        """Resolve ``href`` as written in ``document``, a path from ``root``.

        Raises:
            OpenRefusedError: the link may not be followed.
        """
        files = RootedFiles(root, hidden=False, base=posixpath.dirname(document))
        # A file may be named like an address, so it is looked for first.
        scheme = _SCHEME.match(href)
        is_address = scheme is not None and scheme[1].lower() not in _READ_AS_PATHS
        try:
            target = cls._found(root, lambda: files.linked(href), href)
        except OpenRefusedError as refusal:
            if is_address and refusal.reason in _NO_SUCH_PATH:
                raise OpenRefusedError.unsupported_link() from refusal
            raise
        if is_address and not (root / target.path).exists():
            raise OpenRefusedError.unsupported_link()
        return target

    @classmethod
    def from_path(cls, root: Path, path: str) -> Self:
        """Resolve ``path``, a name chosen in the tree of ``root``.

        A link to a folder leads to the folder itself, which the tree can open.

        Raises:
            OpenRefusedError: the name may not be opened.
        """
        files = RootedFiles(root, hidden=False)
        return cls._found(root, lambda: files.named(path), path)

    @classmethod
    def _found(cls, root: Path, find: Callable[[], RootedFile], name: str) -> Self:
        try:
            found = find()
            is_folder = found.path.is_dir()
            if is_folder:
                found.require_folder()
        except ReadRefusalError as refusal:
            raise OpenRefusedError.from_read(refusal) from refusal
        except OSError as error:  # an unreadable parent folder
            worded = ReadRefusalError.from_os(error, name)
            raise OpenRefusedError.from_read(worded) from error
        path = found.path.relative_to(root.resolve()).as_posix()
        return cls("" if path == "." else path, is_folder)
