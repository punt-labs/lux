"""ClientWriter -- one socket's outgoing bytes, flushed without ever blocking."""

from __future__ import annotations

import socket
import ssl
from typing import Self, final

from punt_lux.kernel.connection_timing import LinkPatience
from punt_lux.kernel.tls_residue import TLS_CALL

__all__ = ["ClientWriter"]

# A peer that cannot start draining its buffer within this long is severed: the
# Hub matches replies by order, so a reply it misses ends its connection.
STUCK_AFTER_SECONDS = 1.0
# A buffer past this many bytes is refused; the peer is not reading at all.
BUFFER_LIMIT_BYTES = 32 * 1024 * 1024
_TLS_RECORD = 16384


@final
class ClientWriter:
    """Appends frames to one client's buffer and flushes what the socket takes.

    Only the connection thread owns a writer. ``flush`` never waits: a socket
    that takes no more leaves the rest buffered. The writer is *stuck* when
    bytes are waiting and none has left for ``patience`` seconds.
    """

    _buffer: bytearray
    _sent: int
    _limit: int
    _patience: float
    _progress_at: float
    _owed: int  # length of a send TLS has yet to take; zero when none is
    __slots__ = (
        "_buffer",
        "_limit",
        "_owed",
        "_patience",
        "_progress_at",
        "_sent",
    )

    def __new__(
        cls,
        *,
        limit: int = BUFFER_LIMIT_BYTES,
        patience: float = STUCK_AFTER_SECONDS,
    ) -> Self:
        self = super().__new__(cls)
        self._buffer = bytearray()
        self._sent = 0  # bytes of ``_buffer`` already on the wire
        self._limit = limit
        self._patience = patience
        self._progress_at = 0.0
        self._owed = 0
        return self

    @classmethod
    def serving(cls, sock: socket.socket) -> Self:
        """Return the writer for ``sock``, as patient as its link."""
        return cls(patience=LinkPatience.over(sock).stretch(STUCK_AFTER_SECONDS))

    def append(self, data: bytes, now: float) -> bool:
        """Queue ``data``; return ``False`` when the buffer would pass its limit."""
        if len(self._buffer) - self._sent + len(data) > self._limit:
            return False
        if not self.pending_bytes > 0:
            self._progress_at = now  # the stuck clock starts when bytes first wait
            self._buffer.clear()
            self._sent = 0
        self._buffer.extend(data)
        return True

    @property
    def pending_bytes(self) -> int:
        """How many bytes are waiting for the socket to take them."""
        return len(self._buffer) - self._sent

    def flush(self, sock: socket.socket, now: float) -> None:
        """Send what ``sock`` will take now; leave the rest buffered.

        Raises:
            OSError: the socket failed; the connection is over.
        """
        # A TLS send reports nothing until all it was given is out, so a long reply
        # handed over whole would look motionless: hand it over a record at a time.
        piece = _TLS_RECORD if isinstance(sock, ssl.SSLSocket) else self._limit
        while self.pending_bytes > 0:
            # TLS must be offered what it wanted to wait on again, at the same length
            length = self._owed or min(self.pending_bytes, piece)
            end = self._sent + length
            try:
                with TLS_CALL, memoryview(self._buffer)[self._sent : end] as view:
                    sent = sock.send(view)
            except (BlockingIOError, InterruptedError):
                return
            except (ssl.SSLWantReadError, ssl.SSLWantWriteError):
                self._owed = length
                return
            if sent == 0:
                return
            self._owed = 0
            self._sent += sent
            self._progress_at = now
        self._buffer.clear()  # fully drained: reclaim the space once, not per send
        self._sent = 0

    def is_stuck(self, now: float) -> bool:
        """Whether bytes have waited ``patience`` seconds with none leaving."""
        return self.pending_bytes > 0 and now - self._progress_at >= self._patience

    def seconds_until_stuck(self, now: float) -> float:
        """Return how long until ``is_stuck`` turns true; zero once it is."""
        return max(0.0, self._progress_at + self._patience - now)
