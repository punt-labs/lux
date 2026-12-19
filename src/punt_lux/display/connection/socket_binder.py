"""SocketBinder -- claims the Display's Unix socket path, or yields to a live owner."""

from __future__ import annotations

import errno
import logging
import socket
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.nonblocking import Nonblocking
from punt_lux.service.display_paths import DisplayPaths

if TYPE_CHECKING:
    from pathlib import Path

logger = logging.getLogger(__name__)

__all__ = ["SocketBinder"]

# EADDRINUSE (Linux) / EEXIST (macOS/BSD): a concurrent binder won the race.
_BIND_RACE_ERRNOS = frozenset({errno.EADDRINUSE, errno.EEXIST})

# Large backlog so a briefly-stalled display (a GPU stall) is not misread as dead:
# far beyond lux's real client count.
_LISTEN_BACKLOG = 128


@final
class SocketBinder:
    """Binds and listens on the socket path under ``DisplayPaths.bind_lock``.

    Self-arbitrating: concurrent binders never unlink or bind over a live owner.
    """

    _paths: DisplayPaths
    __slots__ = ("_paths",)

    def __new__(cls, paths: DisplayPaths) -> Self:
        self = super().__new__(cls)
        self._paths = paths
        return self

    def bind(self) -> socket.socket | None:
        """Bind and listen; return ``None`` if a live display already owns the path.

        A lost bind race (``EADDRINUSE``/``EEXIST``) returns ``None``; any other
        ``OSError`` fails loud. The listener is returned non-blocking.
        """
        path = self._paths.socket_path
        with self._paths.bind_lock():
            if self._paths.is_running():
                logger.info("display already running at %s; exiting", path)
                return None
            self._paths.cleanup_stale()  # unlinks only a confirmed-dead socket
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            path.parent.chmod(0o700)
            return self._listen(path)

    @staticmethod
    def _listen(path: Path) -> socket.socket | None:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.bind(str(path))
            sock.listen(_LISTEN_BACKLOG)
            Nonblocking.set(sock)
        except OSError as exc:
            sock.close()  # close on every failure path: never leak the bound fd
            if exc.errno not in _BIND_RACE_ERRNOS:
                raise  # a real failure (permissions, bad path, listen) fails loud
            logger.info("lost bind race at %s; exiting", path)
            return None
        return sock
