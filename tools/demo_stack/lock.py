"""StackLock — one start or stop transaction at a time per state file."""

from __future__ import annotations

import errno
import fcntl
import os
import stat
from pathlib import Path
from types import TracebackType
from typing import IO, Self, final

from tools.demo_stack.errors import StackError


@final
class StackLock:
    """Hold an exclusive lock on ``<state>.lock`` for a whole start or stop.

    The lock is released when the holder exits or dies, so a crashed ``start``
    never blocks the ``stop`` that cleans up after it.
    """

    _path: Path
    _handle: IO[bytes] | None  # None while the lock is not held
    __slots__ = ("_handle", "_path")

    def __new__(cls, state_path: Path) -> Self:
        self = super().__new__(cls)
        self._path = state_path.with_name(f"{state_path.name}.lock")
        self._handle = None
        return self

    def __enter__(self) -> Self:
        handle = self._open()
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            handle.close()
            if exc.errno not in (errno.EWOULDBLOCK, errno.EAGAIN):
                msg = f"cannot lock {self._path}: {exc}"
                raise StackError(msg) from exc
            msg = (
                f"another demo-stack start or stop holds {self._path}; "
                "wait for it to finish, then retry"
            )
            raise StackError(msg) from exc
        self._handle = handle
        return self

    def _open(self) -> IO[bytes]:
        """Open the lock file without truncating it or following a symlink."""
        flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(self._path, flags, 0o600)
        except OSError as exc:
            msg = (
                f"cannot open the lock file {self._path}: {exc} "
                "(a symlink at that path is refused)"
            )
            raise StackError(msg) from exc
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            msg = f"the lock path {self._path} is not a regular file; remove it"
            raise StackError(msg)
        return os.fdopen(fd, "r+b")

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if self._handle is not None:
            self._handle.close()  # closing releases the flock
            self._handle = None
