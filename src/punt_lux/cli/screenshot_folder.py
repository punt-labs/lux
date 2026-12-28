"""ScreenshotFolder -- where this machine keeps the pictures it asked for."""

from __future__ import annotations

import os
import stat
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Self, final

from punt_lux.service.display_paths import DisplayPaths

if TYPE_CHECKING:
    from punt_lux.wire.operations.display_probe import Screenshot

__all__ = ["ScreenshotFolder"]


@final
class ScreenshotFolder:
    """A private folder of this user's, on the machine running the command."""

    _directory: Path
    __slots__ = ("_directory",)

    def __new__(cls, directory: Path) -> Self:
        self = super().__new__(cls)
        self._directory = directory
        return self

    @classmethod
    def beside_display_socket(cls) -> Self:
        """Return the ``screenshots`` folder next to the Display's socket."""
        return cls(DisplayPaths().socket_path.parent / "screenshots")

    def keep(self, shot: Screenshot) -> Path:
        """Write ``shot`` owner-only into the folder and return the file's path.

        The folder is created at mode 0700 and refused if it is a link or
        another user's, and so is a parent neither this user nor root owns: a
        shared temporary root would let that user pre-create them and redirect
        the write. The file is opened once, by descriptor, so no path is
        reopened after the exclusive create.

        Raises:
            OSError: a folder has the wrong owner, or the file cannot be written.
        """
        directory = self._directory
        directory.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._require_trusted_parent(directory.parent)
        directory.mkdir(mode=0o700, exist_ok=True)
        self._require_own(directory)
        fd, path = tempfile.mkstemp(
            suffix=".png", prefix="lux-screenshot-", dir=directory
        )
        with os.fdopen(fd, "wb") as file:
            file.write(shot.data)
        return Path(path)

    @staticmethod
    def _require_trusted_parent(parent: Path) -> None:
        # Root's counts, link or folder: /tmp is root's, and a link on macOS.
        if parent.lstat().st_uid not in (0, os.getuid()):
            msg = f"screenshot directory {parent} is owned by another user"
            raise PermissionError(msg)

    @staticmethod
    def _require_own(directory: Path) -> None:
        info = directory.lstat()
        if info.st_uid != os.getuid() or not stat.S_ISDIR(info.st_mode):
            msg = f"screenshot directory {directory} is not owned by this user"
            raise PermissionError(msg)
