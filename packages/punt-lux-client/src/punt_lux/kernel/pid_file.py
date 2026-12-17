"""PidFile -- the pid a daemon recorded in its pid file."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Self, final

logger = logging.getLogger(__name__)

__all__ = ["PidFile"]


@final
class PidFile:
    """A daemon's pid file: where it records its pid once it is serving."""

    __slots__ = ("_path",)
    _path: Path

    def __new__(cls, path: Path) -> Self:
        """Bind to the pid file at ``path``; nothing is read yet."""
        self = super().__new__(cls)
        self._path = path
        return self

    # None return = no usable pid file -- genuine absence contract (PY-TS-14).
    def recorded_pid(self) -> int | None:
        """Return the recorded pid, or ``None`` when the file names no process."""
        text = self._text()
        if not text:
            return None
        try:
            pid = int(text)
        except ValueError:
            logger.warning("Pid file %s holds no pid: %r", self._path, text)
            return None
        return pid if pid > 0 else None

    def _text(self) -> str:
        """Return the file's text; empty when it is missing, empty or unreadable.

        A missing file means the daemon is not running, and an empty one means
        it is between truncating the file and writing its pid -- both are quiet.
        """
        try:
            return self._path.read_text().strip()
        except FileNotFoundError:
            return ""
        except OSError as error:
            logger.warning("Could not read pid file %s: %s", self._path, error)
            return ""

    def source(self) -> str:
        """Name this file, for an error message."""
        return f"pid file {self._path}"
