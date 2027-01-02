"""terminals.toml: noticing a change, refusing an unsafe file and parsing it."""

from __future__ import annotations

import errno
import io
import os
import stat
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import ClassVar, Self, cast

from punt_lux.kernel.peer_text import PeerText
from punt_lux.pty.launcher import Launcher, LauncherEntryError
from punt_lux.wire.stream.launcher_requests import LauncherListing


@dataclass(frozen=True, slots=True)
class FileReading:
    """What one version of the file yielded.

    ``stamp`` identifies the version: empty for no file, which is also the
    reading before the first look.
    """

    stamp: tuple[int, ...] = ()
    entries: tuple[Launcher, ...] = ()
    problems: tuple[str, ...] = ()
    allows_runtime: bool = False  # the user's allow_runtime_launchers
    is_usable: bool = True  # false while the file as a whole cannot be read


class LauncherFile:
    """Own the path and turn each new version of the file into a reading."""

    _TOP_KEYS: ClassVar[frozenset[str]] = frozenset(
        {"launcher", "allow_runtime_launchers"}
    )
    MAX_BYTES: ClassVar[int] = 16 * 1024  # so the list fits one control reply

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

    @property
    def shown_path(self) -> str:
        """The path as a person writes it: ``~`` for their home."""
        home = Path.home()
        if not self._path.is_relative_to(home):
            return str(self._path)
        return f"~/{self._path.relative_to(home)}"

    def read(self, last: FileReading, *, host: str = "") -> FileReading:
        """Return ``last`` while the file is unchanged, else what it says now.

        A file that cannot be used keeps ``last``'s entries and reports why; a
        deleted file empties the list, which is the user's choice.
        """
        try:
            found = self._path.stat()
        except FileNotFoundError:
            return self._missing(last)
        except OSError as error:
            return self._unreachable(last, error.errno or 0, str(error))
        # The owner too: making the file yours changes nothing else here.
        stamp = (
            found.st_mtime_ns,
            found.st_size,
            found.st_ino,
            found.st_mode,
            found.st_uid,
        )
        if stamp == last.stamp:
            return last
        return self._changed(last, stamp, host)

    def _changed(
        self, last: FileReading, stamp: tuple[int, ...], host: str
    ) -> FileReading:
        """Keep the last working catalogue if the replacement cannot be read."""
        try:
            return self._parse(stamp, self._trusted_text(), host)
        except tomllib.TOMLDecodeError as error:
            reason = f"not valid TOML: {error}"
        except OSError as error:
            reason = f"cannot be read: {error.strerror}"
        except (ValueError, RecursionError) as error:
            reason = str(error)
        return replace(last, stamp=stamp, problems=(reason,), is_usable=False)

    def _missing(self, last: FileReading) -> FileReading:
        """Empty the list for a deleted file, but not for a link to nothing."""
        if self._path.is_symlink():
            reason = "it links to a file that does not exist; fix the link or remove it"
            return self._unreachable(last, errno.ENOENT, reason)
        return FileReading() if last.stamp else last

    @staticmethod
    def _unreachable(last: FileReading, code: int, reason: str) -> FileReading:
        """Keep ``last``'s entries and say why the file cannot be looked at."""
        if last.stamp == (code,):
            return last
        return replace(last, stamp=(code,), problems=(reason,), is_usable=False)

    def _trusted_text(self) -> str:
        """Return the file's text, if no other local user could have written it.

        The checks are made on the open file, so they cover the bytes read.
        Non-blocking, so a FIFO in its place cannot stall the daemon.

        Raises:
            OSError: The file cannot be opened or read.
            ValueError: It is not a regular file, is owned by someone else, or
                is world-writable, or is over ``MAX_BYTES``.
        """
        # The opener keeps the descriptor the file object's own, so a path that
        # cannot be read as a file (a directory) is closed, not leaked.
        with io.BufferedReader(io.FileIO(self._path, opener=self._nonblocking)) as file:
            found = os.fstat(file.fileno())
            if not stat.S_ISREG(found.st_mode):
                raise ValueError("not a regular file; replace it with a text file")
            if found.st_uid not in (0, os.getuid()):
                raise ValueError("owned by another user; make the file yours")
            if found.st_mode & stat.S_IWOTH:
                raise ValueError("anyone can write it; run chmod o-w on it")
            data = file.read(self.MAX_BYTES + 1)
        if len(data) > self.MAX_BYTES:
            raise ValueError("larger than 16 KiB; remove some launchers or comments")
        return data.decode()

    @staticmethod
    def _nonblocking(path: str, flags: int) -> int:
        return os.open(path, flags | os.O_NONBLOCK)

    def _parse(self, stamp: tuple[int, ...], text: str, host: str) -> FileReading:
        """Return the usable entries of ``text`` and what is wrong with the rest.

        Raises:
            ValueError: The text is not TOML, ``launcher`` is not a list, or
                the names are too long to list together.
        """
        document = tomllib.loads(text)
        tables = document.get("launcher", [])
        if not isinstance(tables, list):
            raise ValueError("write each launcher as a [[launcher]] table")
        problems = [
            f"unknown key {PeerText(key).logged()}; "
            "put launchers in [[launcher]] tables"
            for key in sorted(set(document) - self._TOP_KEYS)
        ]
        allows_runtime = document.get("allow_runtime_launchers", False)
        if not isinstance(allows_runtime, bool):
            problems.append("allow_runtime_launchers must be true or false")
        listed = self._entries(cast("list[object]", tables), problems)
        self._check_size(listed, host)
        return FileReading(stamp, listed, tuple(problems), allows_runtime is True)

    def _check_size(self, listed: tuple[Launcher, ...], host: str) -> None:
        local = tuple(e for e in listed if e.offered_on(host)) if host else listed
        if self.menu(local).listed_size > LauncherListing.MAX_NAME_BYTES:
            raise ValueError(
                "the names are too long together; shorten some names or paths"
            )

    def _entries(
        self, tables: list[object], problems: list[str]
    ) -> tuple[Launcher, ...]:
        entries: list[Launcher] = []
        for number, table in enumerate(tables, start=1):
            try:
                entry = Launcher.from_table(table)
                if any(map(entry.clashes_with, entries)):
                    raise LauncherEntryError(
                        "this name is used twice in the same menu; rename one"
                    )
            except LauncherEntryError as error:
                problems.append(f"{self._label(number, table)}: {error}")
            else:
                entries.append(entry)
        return tuple(entries)

    @staticmethod
    def menu(entries: tuple[Launcher, ...]) -> LauncherListing:
        """Keep names and their optional folders in the same host-filtered order."""
        return LauncherListing(
            tuple(e.name for e in entries),
            folders=LauncherFile._trim([e.folder for e in entries]),
            projects=LauncherFile._trim([e.project for e in entries]),
        )

    @staticmethod
    def _trim(values: list[str]) -> tuple[str, ...]:
        while values and not values[-1]:
            values.pop()
        return tuple(values)

    @staticmethod
    def _label(number: int, table: object) -> str:
        """Say which entry: its place in the file, and its name when it has one."""
        name = (
            cast("dict[str, object]", table).get("name")
            if isinstance(table, dict)
            else None
        )
        if isinstance(name, str) and name:
            return f"launcher {number} {name[: Launcher.MAX_NAME]!r}"
        return f"launcher {number}"
