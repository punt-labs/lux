"""One daemon-owned PTY: spawn, drain, input buffering, resize and reap.

No terminal parsing, socket transport or viewer policy lives here. The parent
reads on a nonblocking master; input is buffered across short writes. Exited
children are reaped independently of whether their last output was drained.
"""

from __future__ import annotations

import contextlib
import errno
import fcntl
import os
import select
import struct
import termios
import time
from collections.abc import Mapping, Sequence
from typing import ClassVar, Self

from punt_lux.pty.environment import NO_EXTRA_ENVIRONMENT
from punt_lux.pty.foreground_program import ForegroundProgram
from punt_lux.pty.input_buffer import InputBuffer
from punt_lux.pty.pty_spawn import PtySpawn
from punt_lux.pty.record_fields import RecordFields
from punt_lux.pty.spawn_failure import ProcessLeftBehindError
from punt_lux.pty.start_report import StartReport
from punt_lux.pty.terminal_child import TerminalChild


class PtyHolder:
    """Owned PTY resource with bounded, single-threaded IO operations."""

    _COALESCE_S: ClassVar[float] = 0.0003
    _BUDGET: ClassVar[int] = 4 * 1024 * 1024
    _TIME_BUDGET_S: ClassVar[float] = 0.002

    _child: TerminalChild
    _start: StartReport
    _fd: int
    _input: InputBuffer
    _reader_open: bool
    _closed: bool
    _budget: int
    _time_budget_s: float

    def __new__(
        cls,
        argv: Sequence[str],
        *,
        cols: int = 80,
        rows: int = 24,
        budget: int = _BUDGET,
        time_budget_s: float = _TIME_BUDGET_S,
        environment: Mapping[str, str] = NO_EXTRA_ENVIRONMENT,
        directory: str = "",
    ) -> Self:
        cls._check_size(cols, rows)
        self = super().__new__(cls)
        self._input = InputBuffer()
        self._reader_open = True
        self._closed = False
        self._budget = budget
        self._time_budget_s = time_budget_s
        self._start = StartReport()
        try:
            self._child, self._fd = PtySpawn.start(
                argv, environment, directory, self._start.fail
            )
        except BaseException:
            self._start.close()
            raise
        self._start.listen()
        try:
            os.set_blocking(self._fd, False)
            self.resize(cols, rows)
        except BaseException as error:
            try:
                self.close()
                self._child.finish()
            except (OSError, RuntimeError) as cleanup:
                raise ProcessLeftBehindError(
                    self._child.pid, str(cleanup), self
                ) from error
            raise
        return self

    @property
    def inherited_descriptors(self) -> tuple[int, ...]:
        """What ``exec`` must leave open: the master and an unread start report."""
        master = () if self._closed else (self._fd,)
        return (*master, *self._start.inherited_descriptors)

    def record(self) -> dict[str, object]:
        """Return the holder for a hand-over."""
        return {
            "child": self._child.record(),
            "start": self._start.record(),
            "master": -1 if self._closed else self._fd,
            "reading": self._reader_open,
            "input": RecordFields.encoded(self._input.pending),
        }

    @classmethod
    def from_record(cls, fields: RecordFields) -> Self:
        """Take back a program and the master ``exec`` left open."""
        self = super().__new__(cls)
        self._child = TerminalChild.from_record(fields.child("child"))
        self._start = StartReport.from_record(fields.child("start"))
        self._fd = fields.integer("master")
        self._closed = self._fd < 0
        self._reader_open = fields.flag("reading")
        self._budget, self._time_budget_s = cls._BUDGET, cls._TIME_BUDGET_S
        self._input = InputBuffer()
        self._input.append(fields.blob("input"))
        return self

    @property
    def alive(self) -> bool:
        """The PTY still has output to read, possibly after the child exits."""
        return self._reader_open and not self._closed

    @property
    def pid(self) -> int:
        return self._child.pid

    @property
    def exit_code(self) -> int | None:
        return self._child.exit_code

    @property
    def never_started(self) -> bool:
        """Whether the child could not start its program, so ran nothing."""
        return self._start.never_started()

    def wake_descriptors(self) -> tuple[int, ...]:
        """Return the master while ``pump`` will still read it.

        After EOF or close a master stays readable (hang-up) yet is never read
        again, so offering it would turn the daemon's wait into a busy loop.
        """
        return (self._fd,) if self.alive else ()

    def pump(self) -> bytes:
        """Drain available output within byte/time bounds, even without viewers."""
        if self._closed:
            self._child.poll()
            return b""
        self._flush_input()
        output = bytearray()
        deadline = time.monotonic() + self._time_budget_s
        while self._reader_open and len(output) < self._budget:
            left = deadline - time.monotonic()
            if left <= 0:
                break
            # A short wait batches a burst into one frame; a long one delays an
            # echo, and the daemon loop now wakes for whatever arrives later.
            wait = min(self._COALESCE_S, left) if output else 0.0
            if not select.select([self._fd], [], [], wait)[0]:
                break
            data = self._read(min(64 * 1024, self._budget - len(output)))
            if not data:
                break
            output.extend(data)
        self._child.poll()
        return bytes(output)

    def foreground(self) -> ForegroundProgram:
        """Return the program leading the terminal's foreground group."""
        return (
            ForegroundProgram.none() if self._closed else ForegroundProgram.of(self._fd)
        )

    def write(self, data: bytes) -> None:
        if not self.alive or self._child.reaped:
            return
        self._input.append(data)
        self._flush_input()

    def resize(self, cols: int, rows: int) -> None:
        self._check_size(cols, rows)
        if not self._closed:
            fcntl.ioctl(
                self._fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0)
            )

    def close(self, *, until: float | None = None) -> bool:
        """Release the master once; return true when group cleanup has completed.

        ``until`` is the caller's ``time.monotonic`` deadline for the group signal.
        """
        if not self._closed:
            self._closed = True
            self._reader_open = False
            self._input.clear()
            self._start.close()
            with contextlib.suppress(OSError):
                os.close(self._fd)
        return self._child.stop(until=until)

    def reap(self) -> bool:
        return self._child.poll()

    def _read(self, size: int) -> bytes:
        try:
            data = os.read(self._fd, size)
        except BlockingIOError:
            return b""
        except OSError as error:
            if error.errno != errno.EIO:
                raise
            data = b""
        if not data:
            self._reader_open = False
        return data

    def _flush_input(self) -> None:
        if not self._child.reaped:
            try:
                self._input.flush(self._fd)
            except OSError as error:
                if error.errno not in (errno.EIO, errno.EPIPE):
                    raise
                self._input.clear()

    @staticmethod
    def _check_size(cols: int, rows: int) -> None:
        if not 1 <= cols <= 1024 or not 1 <= rows <= 512:
            raise ValueError("terminal grid is outside the supported bounds")
