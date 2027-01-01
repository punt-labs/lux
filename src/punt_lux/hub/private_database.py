"""Open a private SQLite store inside the Hub's user-only state directory."""

from __future__ import annotations

import os
import sqlite3
import stat
from contextlib import ExitStack, suppress
from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from pathlib import Path


@final
class PrivateDatabase:
    """Open offline-restored files in a directory controlled by the Hub user.

    The account and its directory hierarchy are trusted. Restoring or replacing
    a database while the Hub is running is unsupported: Python's SQLite API
    cannot bind a connection to an already validated file descriptor.
    """

    __slots__ = ()

    @staticmethod
    def connect(path: Path) -> sqlite3.Connection:
        """Restrict access before SQLite reads any contents.

        Raises:
            OSError: the file is unsafe or its permissions cannot be restricted.
            sqlite3.Error: SQLite cannot open the database.
        """
        PrivateDatabase._require_directory(path.parent)
        # Closing a second descriptor for an open database can release this
        # process's SQLite locks. Only open a descriptor for exclusive creation.
        with suppress(FileExistsError):
            path.touch(mode=0o600, exist_ok=False)
        held = path.lstat()
        if (
            not stat.S_ISREG(held.st_mode)
            or held.st_uid != os.getuid()
            or held.st_nlink != 1
        ):
            raise PermissionError("expected a private Hub database")
        if stat.S_IMODE(held.st_mode) != 0o600:
            path.chmod(0o600, follow_symlinks=False)
        return PrivateDatabase._open_checked(path, held)

    @staticmethod
    def _require_directory(directory: Path) -> None:
        parent = directory.lstat()
        if (
            not stat.S_ISDIR(parent.st_mode)
            or parent.st_uid != os.getuid()
            or parent.st_mode & (stat.S_IWGRP | stat.S_IWOTH)
        ):
            raise PermissionError(
                "Hub database directory must be owned and writable only by its user"
            )

    @staticmethod
    def _open_checked(path: Path, held: os.stat_result) -> sqlite3.Connection:
        # SQLite resolves symlinks itself. Check its actual filename even when
        # the original directory entry was restored during connect. Never let
        # SQLite create a replacement if the checked file has disappeared.
        expected = path.parent.resolve(strict=True) / path.name
        with ExitStack() as cleanup:
            db = sqlite3.connect(expected.as_uri() + "?mode=rw", uri=True)
            cleanup.callback(db.close)
            opened = db.execute("PRAGMA database_list").fetchone()[2]
            current = path.lstat()
            if (
                opened != str(expected)
                or not os.path.samestat(held, current)
                or current.st_nlink != 1
                or current.st_uid != os.getuid()
                or stat.S_IMODE(current.st_mode) != 0o600
            ):
                raise PermissionError("Hub database changed while opening")
            cleanup.pop_all()
            return db
