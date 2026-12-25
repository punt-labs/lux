"""A forked child's word that it could not enter its directory."""

from __future__ import annotations

import contextlib
import os
from typing import Self


class EntryReport:
    """Carry one refusal from the child to the daemon through a pipe.

    The exit status cannot carry it: a shell that did start also ends with 127
    when the user mistypes a command and leaves. Both ends close on exec, and
    the daemon never waits to read.
    """

    _read_fd: int  # -1 once the answer is in
    _write_fd: int  # -1 once the daemon has let go of it
    _refused: bool

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._read_fd, self._write_fd = os.pipe()
        os.set_blocking(self._read_fd, False)
        self._refused = False
        return self

    def refuse(self) -> None:
        """Say, in the child, that the directory could not be entered."""
        with contextlib.suppress(OSError):
            os.write(self._write_fd, b"!")

    def listen(self) -> None:
        """Keep only the reading end, in the daemon, once the child is forked."""
        if self._write_fd >= 0:
            os.close(self._write_fd)
            self._write_fd = -1

    def refused(self) -> bool:
        """Say whether the child reported that it could not enter."""
        if self._read_fd >= 0:
            try:
                self._refused = bool(os.read(self._read_fd, 1))
            except BlockingIOError:
                return False  # the child has neither run its program nor failed
            self._shut()
        return self._refused

    def close(self) -> None:
        """Release the pipe, keeping any answer already sent."""
        self.listen()
        self.refused()
        self._shut()

    def _shut(self) -> None:
        if self._read_fd >= 0:
            os.close(self._read_fd)
            self._read_fd = -1
