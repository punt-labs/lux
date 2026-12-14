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
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            msg = f"cannot create the lock directory {self._path.parent}: {exc}"
            raise StackError(msg) from exc
        flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC
        try:
            fd = os.open(self._path, flags, 0o600)
        except OSError as exc:
            raise self._open_error(exc) from exc
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                os.close(fd)
                raise StackError(self._not_regular())
            return os.fdopen(fd, "r+b")
        except OSError as exc:
            os.close(fd)
            msg = f"cannot inspect the lock file {self._path}: {exc}"
            raise StackError(msg) from exc

    def _not_regular(self) -> str:
        return f"the lock path {self._path} is not a regular file; remove it"

    def _open_error(self, exc: OSError) -> StackError:
        if exc.errno == errno.ELOOP:
            return StackError(f"the lock path {self._path} is a symlink; remove it")
        if exc.errno in (errno.EISDIR, errno.ENXIO):
            return StackError(self._not_regular())
        return StackError(f"cannot open the lock file {self._path}: {exc}")

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if self._handle is not None:
            self._handle.close()  # closing releases the flock
            self._handle = None
