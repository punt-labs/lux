"""LoopWaker -- wakes the connection loop out of its ``select``."""

from __future__ import annotations

import socket
from typing import Self, final

__all__ = ["LoopWaker"]


@final
class LoopWaker:
    """A socketpair: ``poke`` from any thread makes the loop's ``select`` return."""

    _reader: socket.socket
    _writer: socket.socket
    __slots__ = ("_reader", "_writer")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._reader, self._writer = socket.socketpair()
        self._reader.settimeout(0.0)
        self._writer.settimeout(0.0)
        return self

    @property
    def readable(self) -> socket.socket:
        """The end the loop selects on."""
        return self._reader

    def poke(self) -> None:
        """Wake the loop; a full pipe already has a wake pending."""
        try:
            self._writer.send(b"\0")
        except (BlockingIOError, OSError):
            return

    def drain(self) -> None:
        """Discard pending wake bytes."""
        try:
            while self._reader.recv(4096):
                pass
        except BlockingIOError:
            return

    def close(self) -> None:
        """Close both ends."""
        self._reader.close()
        self._writer.close()
