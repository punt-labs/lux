"""StackLock — one start or stop transaction at a time per state file."""

from __future__ import annotations

import errno
import fcntl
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
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            handle = self._path.open("wb")
        except OSError as exc:
            msg = f"cannot open the lock file {self._path}: {exc}"
            raise StackError(msg) from exc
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

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if self._handle is not None:
            self._handle.close()  # closing releases the flock
            self._handle = None
