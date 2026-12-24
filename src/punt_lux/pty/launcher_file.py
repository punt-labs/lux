"""terminals.toml: noticing a change, refusing an unsafe file and parsing it."""

from __future__ import annotations

import os
import stat
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import ClassVar, Self, cast

from punt_lux.pty.launcher import Launcher, LauncherEntryError


@dataclass(frozen=True, slots=True)
class FileReading:
    """What one version of the file yielded.

    ``stamp`` identifies the version: empty for no file, which is also the
    reading before the first look.
    """

    stamp: tuple[int, ...] = ()
    entries: tuple[Launcher, ...] = ()
    problems: tuple[str, ...] = ()


class LauncherFile:
    """Own the path and turn each new version of the file into a reading."""

    _TOP_KEYS: ClassVar[frozenset[str]] = frozenset(
        {"launcher", "allow_runtime_launchers"}
    )

    _path: Path

    def __new__(cls, path: Path) -> Self:
        self = super().__new__(cls)
        self._path = path
        return self

    @classmethod
    def default(cls) -> Self:
        """Return the user's own file."""
        return cls(Path.home() / ".punt-labs" / "lux" / "terminals.toml")

    @property
    def path(self) -> Path:
        return self._path

    def read(self, last: FileReading) -> FileReading:
        """Return ``last`` while the file is unchanged, else what it says now.

        A file that cannot be used keeps ``last``'s entries and reports why; a
        deleted file empties the list, which is the user's choice.
        """
        try:
            found = self._path.stat()
        except FileNotFoundError:
            return FileReading() if last.stamp else last
        except OSError as error:
            broken = replace(last, stamp=(error.errno or 0,), problems=(str(error),))
            return last if broken.stamp == last.stamp else broken
        stamp = (found.st_mtime_ns, found.st_size, found.st_ino, found.st_mode)
        if stamp == last.stamp:
            return last
        try:
            return self._parse(stamp, self._trusted_text())
        except (OSError, ValueError, RecursionError) as error:
            return replace(last, stamp=stamp, problems=(str(error),))

    def _trusted_text(self) -> str:
        """Return the file's text, if no other local user could have written it.

        The checks are made on the open file, so they cover the bytes read.
        Non-blocking, so a FIFO in its place cannot stall the daemon.

        Raises:
            OSError: The file cannot be opened or read.
            ValueError: It is not a regular file, is owned by someone else, or
                is world-writable.
        """
        with os.fdopen(os.open(self._path, os.O_RDONLY | os.O_NONBLOCK), "rb") as file:
            found = os.fstat(file.fileno())
            if not stat.S_ISREG(found.st_mode):
                raise ValueError("not a regular file")
            if found.st_uid not in (0, os.getuid()):
                raise ValueError("owned by another user")
            if found.st_mode & stat.S_IWOTH:
                raise ValueError("world-writable")
            return file.read().decode()

    def _parse(self, stamp: tuple[int, ...], text: str) -> FileReading:
        """Return the usable entries of ``text`` and what is wrong with the rest.

        Raises:
            ValueError: The text is not TOML, or ``launcher`` is not a list.
        """
        document = tomllib.loads(text)
        tables = document.get("launcher", [])
        if not isinstance(tables, list):
            raise ValueError("launcher must be written as [[launcher]] tables")
        problems = [
            f"unknown key {key!r}" for key in sorted(set(document) - self._TOP_KEYS)
        ]
        entries: dict[str, Launcher] = {}
        for number, table in enumerate(cast("list[object]", tables), start=1):
            try:
                entry = Launcher.from_table(table)
                if entry.name in entries:
                    raise LauncherEntryError(f"duplicate name {entry.name!r}")
            except LauncherEntryError as error:
                problems.append(f"launcher {number}: {error}")
            else:
                entries[entry.name] = entry
        return FileReading(stamp, tuple(entries.values()), tuple(problems))
