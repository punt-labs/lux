"""ClientWriter -- one socket's outgoing bytes, flushed without ever blocking."""

from __future__ import annotations

import socket
from typing import Self, final

__all__ = ["ClientWriter"]

# A peer that cannot start draining its buffer within this long is severed: the
# Hub matches replies by order, so a reply it misses ends its connection.
STUCK_AFTER_SECONDS = 1.0
# A buffer past this many bytes is refused; the peer is not reading at all.
BUFFER_LIMIT_BYTES = 32 * 1024 * 1024


@final
class ClientWriter:
    """Appends frames to one client's buffer and flushes what the socket takes.

    Only the connection thread owns a writer. ``flush`` never waits: a socket
    that takes no more leaves the rest buffered. The writer is *stuck* when
    bytes are waiting and none has left for ``patience`` seconds.
    """

    _buffer: bytearray
    _limit: int
    _patience: float
    _progress_at: float
    __slots__ = ("_buffer", "_limit", "_patience", "_progress_at")

    def __new__(
        cls,
        *,
        limit: int = BUFFER_LIMIT_BYTES,
        patience: float = STUCK_AFTER_SECONDS,
    ) -> Self:
        self = super().__new__(cls)
        self._buffer = bytearray()
        self._limit = limit
        self._patience = patience
        self._progress_at = 0.0
        return self

    @property
    def has_pending(self) -> bool:
        """Whether bytes are waiting for the socket to take them."""
        return bool(self._buffer)

    def append(self, data: bytes, now: float) -> bool:
        """Queue ``data``; return ``False`` when the buffer would pass its limit."""
        if len(self._buffer) + len(data) > self._limit:
            return False
        if not self._buffer:
            self._progress_at = now  # the stuck clock starts when bytes first wait
        self._buffer.extend(data)
        return True

    def flush(self, sock: socket.socket, now: float) -> None:
        """Send what ``sock`` will take now; leave the rest buffered.

        Raises:
            OSError: the socket failed; the connection is over.
        """
        while self._buffer:
            try:
                sent = sock.send(self._buffer)
            except (BlockingIOError, InterruptedError):
                return
            if sent == 0:
                return
            del self._buffer[:sent]
            self._progress_at = now

    def is_stuck(self, now: float) -> bool:
        """Whether bytes have waited ``patience`` seconds with none leaving."""
        return bool(self._buffer) and now - self._progress_at >= self._patience

    def seconds_until_stuck(self, now: float) -> float:
        """Return how long until ``is_stuck`` turns true; zero once it is."""
        return max(0.0, self._progress_at + self._patience - now)
