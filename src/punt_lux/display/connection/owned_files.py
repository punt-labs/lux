"""OwnedFiles -- the pid file and socket path this process may remove."""

from __future__ import annotations

import os
import stat
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["OwnedFiles"]


@final
class OwnedFiles:
    """Remembers which pid file and socket are ours and removes only those.

    A successor Display may have rewritten the pid file or rebound the socket
    path by the time ``remove`` runs; whatever it now holds is left alone. The
    pid file is ours while it holds this process's pid, the socket while it is
    still the socket (same inode) that was bound when ownership was recorded.
    """

    _socket_path: Path
    _pid_path: Path
    _pid: int
    _socket_inode: int
    __slots__ = ("_pid", "_pid_path", "_socket_inode", "_socket_path")

    def __new__(cls, *, socket_path: Path, pid_path: Path) -> Self:
        """Record ownership; the socket must already be bound at its path.

        Raises:
            FileNotFoundError: no socket exists at ``socket_path`` to claim.
        """
        self = super().__new__(cls)
        self._socket_path = socket_path
        self._pid_path = pid_path
        self._pid = os.getpid()
        self._socket_inode = socket_path.stat().st_ino
        return self

    def remove(self) -> None:
        """Delete the pid file and socket path that are still ours."""
        self._remove_pid_file_if_ours()
        self._remove_socket_if_ours()

    def _remove_pid_file_if_ours(self) -> None:
        try:
            recorded = self._pid_path.read_text().strip()
        except OSError:
            return
        if recorded == str(self._pid):
            self._pid_path.unlink(missing_ok=True)

    def _remove_socket_if_ours(self) -> None:
        try:
            info = self._socket_path.stat()
        except OSError:
            return
        if stat.S_ISSOCK(info.st_mode) and info.st_ino == self._socket_inode:
            self._socket_path.unlink(missing_ok=True)
