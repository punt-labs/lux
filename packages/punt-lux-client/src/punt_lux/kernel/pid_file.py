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
        try:
            pid = int(self._path.read_text().strip())
        except FileNotFoundError:
            return None  # the daemon is not running: no record is the normal answer
        except (ValueError, OSError) as error:
            logger.warning("Could not read pid file %s: %s", self._path, error)
            return None
        return pid if pid > 0 else None

    def source(self) -> str:
        """Name this file, for an error message."""
        return f"pid file {self._path}"
