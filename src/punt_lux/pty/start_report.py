"""A forked child's word that its program never started."""

from __future__ import annotations

import contextlib
import os
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from punt_lux.pty.record_fields import RecordFields


class StartReport:
    """Carry one failure to start from the child to the daemon through a pipe.

    The exit status cannot carry it: a shell that did start also ends with 127
    when the user mistypes a command and leaves. Both ends close on exec, and
    the daemon never waits to read.
    """

    _read_fd: int  # -1 once the answer is in
    _write_fd: int  # -1 once the daemon has let go of it
    _failed: bool

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._read_fd, self._write_fd = os.pipe()
        os.set_blocking(self._read_fd, False)
        self._failed = False
        return self

    @property
    def inherited_descriptors(self) -> tuple[int, ...]:
        """The unread pipe, which new daemon code must inherit to read."""
        return (self._read_fd,) if self._read_fd >= 0 else ()

    def record(self) -> dict[str, object]:
        """Return the report for a hand-over."""
        return {"pipe": self._read_fd, "failed": self._failed}

    @classmethod
    def from_record(cls, fields: RecordFields) -> Self:
        """Take back a report, and its pipe if it was still unread."""
        self = super().__new__(cls)
        self._read_fd, self._write_fd = fields.integer("pipe"), -1
        self._failed = fields.flag("failed")
        return self

    def fail(self) -> None:
        """Say, in the child, that the program could not be started."""
        with contextlib.suppress(OSError):
            os.write(self._write_fd, b"!")

    def listen(self) -> None:
        """Keep only the reading end, in the daemon, once the child is forked."""
        if self._write_fd >= 0:
            os.close(self._write_fd)
            self._write_fd = -1

    def never_started(self) -> bool:
        """Say whether the child reported that it ran no program."""
        if self._read_fd >= 0:
            try:
                self._failed = bool(os.read(self._read_fd, 1))
            except BlockingIOError:
                return False  # the child has neither run its program nor failed
            self._shut()
        return self._failed

    def close(self) -> None:
        """Release the pipe, keeping any answer already sent."""
        self.listen()
        self.never_started()
        self._shut()

    def _shut(self) -> None:
        if self._read_fd >= 0:
            os.close(self._read_fd)
            self._read_fd = -1
