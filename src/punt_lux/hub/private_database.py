"""Open a private SQLite store inside the Hub's user-only state directory."""

from __future__ import annotations

import os
import sqlite3
import stat
from contextlib import suppress
from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from pathlib import Path


@final
class PrivateDatabase:
    """Keep restored report and board files private without disturbing live locks."""

    __slots__ = ()

    @staticmethod
    def connect(path: Path) -> sqlite3.Connection:
        """Restrict access before SQLite reads any contents.

        Raises:
            OSError: the file is unsafe or its permissions cannot be restricted.
            sqlite3.Error: SQLite cannot open the database.
        """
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
        return sqlite3.connect(path)
