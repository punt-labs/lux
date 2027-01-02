"""RecordReader -- reads one client socket into a frame reader, TLS-aware."""

from __future__ import annotations

import socket
import ssl
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.connection.stream_ended_error import StreamEndedError
from punt_lux.kernel.tls_residue import TLS_CALL
from punt_lux.wire.model import HEADER_SIZE, MAX_MESSAGE_SIZE

if TYPE_CHECKING:
    from punt_lux.wire.model import FrameReader

__all__ = ["RecordReader"]

_RECV_BYTES = 262144


@final
class RecordReader:
    """Feeds what a non-blocking socket holds into a ``FrameReader``.

    A TLS socket needs two more rules than a plain one. A read can ask to *write*
    first (a renegotiation record), which is an event to wait on, not a death. And
    OpenSSL may hold whole decrypted records the kernel no longer reports as
    readable, so they are drained in the same pass.
    """

    _sock: socket.socket
    _reader: FrameReader
    _is_wanting_write: bool
    __slots__ = ("_is_wanting_write", "_reader", "_sock")

    def __new__(cls, sock: socket.socket, reader: FrameReader) -> Self:
        self = super().__new__(cls)
        self._sock = sock
        self._reader = reader
        self._is_wanting_write = False
        return self

    @property
    def is_wanting_write(self) -> bool:
        """Whether the last read stopped until the socket becomes writable."""
        return self._is_wanting_write

    def read(self) -> None:
        """Feed the reader what the socket holds now; return at once if nothing is.

        Raises:
            StreamEndedError: the peer closed its end, the socket failed, or the
                reader holds more than one frame can need.
        """
        self._is_wanting_write = False
        try:
            with TLS_CALL:
                self._read_available()
        except OSError as exc:
            msg = f"read failed: {exc}"
            raise StreamEndedError(msg) from exc
        if self._reader.buffer_size > MAX_MESSAGE_SIZE + HEADER_SIZE:
            msg = "the client overran the frame buffer"
            raise StreamEndedError(msg)

    def _read_available(self) -> None:
        try:
            data = self._sock.recv(_RECV_BYTES)
            if not data:
                msg = "the client closed its end"
                raise StreamEndedError(msg)
            self._reader.feed(data)
            self._drain_backlog()
        except (BlockingIOError, InterruptedError, ssl.SSLWantReadError):
            return
        except ssl.SSLWantWriteError:
            self._is_wanting_write = True

    def _drain_backlog(self) -> None:
        while isinstance(self._sock, ssl.SSLSocket) and self._sock.pending():
            more = self._sock.recv(_RECV_BYTES)
            if not more:
                return
            self._reader.feed(more)
