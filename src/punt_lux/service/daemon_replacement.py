"""Whether a new terminal daemon answers after the supervisor's restart."""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.kernel.socket_owner import SocketOwner

if TYPE_CHECKING:
    from pathlib import Path

logger = logging.getLogger(__name__)


@final
class DaemonReplacement:
    """Remember what served the socket, to know its successor.

    A supervisor reports success once it has started a process, which says
    nothing of whether that process serves anyone.
    """

    WAIT_S: ClassVar[float] = 30.0
    POLL_S: ClassVar[float] = 0.1

    _socket: Path
    _old_pid: int  # 0 when nothing answered
    _old_node: tuple[int, int] | None  # None: no socket file before the restart

    def __new__(cls, socket: Path, old_pid: int) -> Self:
        """Call before the restart; ``old_pid`` is 0 when nothing answered."""
        self = super().__new__(cls)
        self._socket, self._old_pid = socket, old_pid
        self._old_node = self._node()
        return self

    def is_answering(self) -> bool:
        """Wait up to ``WAIT_S`` for another process to serve the socket."""
        deadline = time.monotonic() + self.WAIT_S
        while time.monotonic() < deadline:
            if self._is_new(SocketOwner(self._socket).pid() or 0):
                return True
            time.sleep(self.POLL_S)
        logger.info(
            "No new terminal daemon answered at %s (old pid %d)",
            self._socket,
            self._old_pid,
        )
        return False

    def _is_new(self, pid: int) -> bool:
        if not pid:
            return False
        # With no old pid to differ from, only a new socket file shows a successor.
        if not self._old_pid:
            return self._node() != self._old_node
        return pid != self._old_pid

    def _node(self) -> tuple[int, int] | None:
        try:
            info = self._socket.lstat()
        except FileNotFoundError:
            return None
        return info.st_ino, info.st_mtime_ns
