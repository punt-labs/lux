"""The process id of the peer on a local Unix socket, as the kernel reports it."""

from __future__ import annotations

import socket
import struct


class PeerProcess:
    """Name the process holding the other end of a connected socket."""

    @staticmethod
    def pid(peer: socket.socket) -> int:
        """Return the peer's process id; raise OSError if the kernel cannot say."""
        option = getattr(socket, "SO_PEERCRED", None)
        if isinstance(option, int):
            raw = peer.getsockopt(socket.SOL_SOCKET, option, 12)
            pid, _uid, _gid = struct.unpack("iII", raw)
            return int(pid)
        # macOS keeps the peer pid under SOL_LOCAL (0) as LOCAL_PEERPID (2).
        (pid,) = struct.unpack("i", peer.getsockopt(0, 2, 4))
        return int(pid)
