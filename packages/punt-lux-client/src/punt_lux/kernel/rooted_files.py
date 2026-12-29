"""Read files below one root directory, and nothing outside it."""

from __future__ import annotations

import os
import stat
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Self, final
from urllib.parse import unquote

from punt_lux.kernel.read_refusal import ReadRefusalError

__all__ = ["RootedFile", "RootedFiles"]

# A FIFO opened without O_NONBLOCK waits for a writer that may never come.
_LAST = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
_FOLDER = _LAST | os.O_DIRECTORY


@final
class RootedFile:
    """One name resolved below a root, read through descriptors only.

    Resolving and opening are separate moments, so the path is opened one
    component at a time without following symlinks: whatever was swapped in
    between is refused rather than read.
    """

    _root: Path
    _path: Path
    _name: str
    __slots__ = ("_name", "_path", "_root")

    def __new__(cls, root: Path, path: Path, name: str) -> Self:
        """Take a resolved ``path`` under the resolved ``root``, asked as ``name``."""
        self = super().__new__(cls)
        self._root = root
        self._path = path
        self._name = name
        return self

    @property
    def path(self) -> Path:
        """Return the resolved path, for a reader that can only take a path."""
        return self._path

    def read(self, limit: int) -> bytes:
        """Return the bytes of a regular file of at most ``limit`` bytes.

        Raises:
            ReadRefusalError: it is not such a file, or cannot be read.
        """
        with self._opened_file(limit) as fd, os.fdopen(fd, "rb", closefd=False) as file:
            data = file.read(limit + 1)
        if len(data) > limit:  # the file grew after it was measured
            raise ReadRefusalError.too_large(len(data))
        return data

    def require_file(self, limit: int) -> None:
        """Check a regular file of at most ``limit`` bytes, reading none of it.

        Raises:
            ReadRefusalError: it is not such a file, or cannot be opened.
        """
        with self._opened_file(limit):
            pass

    def require_folder(self) -> None:
        """Check that this is a folder.

        Raises:
            ReadRefusalError: it is not one, or cannot be opened.
        """
        with self._opened() as fd:
            if not stat.S_ISDIR(os.fstat(fd).st_mode):
                raise ReadRefusalError.not_folder(self._name)

    @contextmanager
    def _opened_file(self, limit: int) -> Generator[int]:
        with self._opened() as fd:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                raise ReadRefusalError.not_file(self._name)
            if info.st_size > limit:
                raise ReadRefusalError.too_large(info.st_size)
            yield fd

    @contextmanager
    def _opened(self) -> Generator[int]:
        try:
            fd = self._descend()
            try:
                yield fd
            finally:
                os.close(fd)
        except OSError as exc:
            raise ReadRefusalError.from_os(exc, self._name) from exc

    def _descend(self) -> int:
        parts = self._path.relative_to(self._root).parts
        fd = os.open(self._root, _FOLDER if parts else _LAST)
        for depth, part in enumerate(parts, start=1):
            try:
                below = self._step(fd, part, _LAST if depth == len(parts) else _FOLDER)
            finally:
                os.close(fd)
            fd = below
        return fd

    def _step(self, folder: int, part: str, flags: int) -> int:
        try:
            return os.open(part, flags, dir_fd=folder)
        except OSError as exc:
            # Linux and macOS report a refused symlink by different errors.
            try:
                found = os.stat(part, dir_fd=folder, follow_symlinks=False)
            except OSError:
                raise exc from None
            if stat.S_ISLNK(found.st_mode):
                raise ReadRefusalError.link_out(self._name) from exc
            raise


@final
class RootedFiles:
    """The files below ``root`` that a name may reach.

    A name is resolved from ``base``, a folder below the root. A root that holds
    the home directory reaches nothing. With ``hidden`` off, a segment starting
    with ``.`` is refused, both as asked and as a symlink leads to it, unless it
    is part of ``base`` itself: what lies beside a hidden document is reached.
    """

    _root: Path
    _spelled: Path
    _base: str
    _hidden: bool
    __slots__ = ("_base", "_hidden", "_root", "_spelled")

    def __new__(cls, root: Path | str, *, hidden: bool = True, base: str = "") -> Self:
        """Resolve ``root`` once; ``base`` is relative to it."""
        self = super().__new__(cls)
        self._spelled = Path(root)
        self._root = self._spelled.resolve()
        self._base = base
        self._hidden = hidden
        return self

    @property
    def base_path(self) -> Path:
        """Return the folder names resolve from, spelled as the root was given."""
        return self._spelled / self._base

    def linked(self, href: str) -> RootedFile:
        """Return the file a document's link names.

        The query and fragment are cut and the rest percent-decoded once; every
        check sees the decoded name, and nothing is decoded after it.

        Raises:
            ReadRefusalError: the name may not be read.
        """
        return self.named(unquote(href.partition("#")[0].partition("?")[0]))

    def named(self, name: str) -> RootedFile:
        """Return the file a relative ``name`` refers to.

        Raises:
            ReadRefusalError: the name is absolute, leaves the root, or is barred.
        """
        if "\x00" in name:
            raise ReadRefusalError.unreadable("the name holds a zero byte")
        if (
            name.lower().startswith("file:")
            or Path(name).is_absolute()
            or self._climbs_out(Path(self._base, name))
        ):
            raise ReadRefusalError.outside(name)
        return self._found(self._root / self._base / name, name)

    def at(self, path: Path) -> RootedFile:
        """Return the file a host ``path`` refers to, absolute or not.

        Raises:
            ReadRefusalError: it leaves the root or is barred.
        """
        return self._found(path, str(path))

    def _found(self, path: Path, name: str) -> RootedFile:
        if Path.home().is_relative_to(self._root):
            raise ReadRefusalError.home()
        try:
            resolved = path.resolve()
        except OSError as exc:
            raise ReadRefusalError.from_os(exc, name) from exc
        except ValueError as exc:
            raise ReadRefusalError.unreadable("the name cannot be read") from exc
        if not resolved.is_relative_to(self._root):
            # A name spelled inside the root can only have left it by a symlink.
            spelled = Path(os.path.normpath(path))
            refusal = (
                ReadRefusalError.link_out
                if self._below(spelled) is not None
                else ReadRefusalError.outside
            )
            raise refusal(name)
        if not self._hidden and self._is_hidden(path, resolved):
            raise ReadRefusalError.hidden(name)
        return RootedFile(self._root, resolved, name)

    def _below(self, path: Path) -> Path | None:
        """Return ``path`` relative to the root as spelled or resolved, if under it."""
        for root in (self._spelled, self._root):
            if path.is_relative_to(root):
                return path.relative_to(root)
        return None  # not spelled under the root at all

    def _is_hidden(self, asked: Path, resolved: Path) -> bool:
        base = Path(self._base).parts
        reached = resolved.relative_to(self._root).parts
        shared = 0
        while shared < min(len(base), len(reached)) and base[shared] == reached[shared]:
            shared += 1
        parts = reached[shared:]
        if (requested := self._below(asked)) is not None:
            added = requested.parts
            parts += added[len(base) :] if added[: len(base)] == base else added
        return any(part.startswith(".") and part != ".." for part in parts)

    @staticmethod
    def _climbs_out(relative: Path) -> bool:
        depth = 0
        for part in relative.parts:
            depth += -1 if part == ".." else 1
            if depth < 0:
                return True
        return False
