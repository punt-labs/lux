"""ClientConnection -- one accepted client: its socket, reader and writer."""

from __future__ import annotations

import socket
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.connection.client_writer import ClientWriter
from punt_lux.wire.model import (
    HEADER_SIZE,
    MAX_MESSAGE_SIZE,
    FrameReader,
    encode_message,
)
from punt_lux.wire.model.messages.wire_vocabulary import CLIENT_VOCABULARY

if TYPE_CHECKING:
    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.wire.model import Message

__all__ = ["ClientConnection", "ConnectionEndedError"]

_RECV_BYTES = 262144


class ConnectionEndedError(Exception):
    """The client's connection is over; ``str`` says why."""


@final
class ClientConnection:
    """A client the connection thread accepted.

    ``receive`` and ``send`` never block. Each raises ``ConnectionEndedError`` when
    the connection can go on no longer, so the loop ends it in one place.
    """

    _generation: ClientGeneration
    _sock: socket.socket
    _reader: FrameReader
    _writer: ClientWriter
    __slots__ = ("_generation", "_reader", "_sock", "_writer")

    def __new__(
        cls,
        generation: ClientGeneration,
        sock: socket.socket,
        writer: ClientWriter,
    ) -> Self:
        self = super().__new__(cls)
        self._generation = generation
        self._sock = sock
        sock.settimeout(0.0)
        self._reader = FrameReader()
        self._writer = writer
        return self

    @property
    def generation(self) -> ClientGeneration:
        """The name this connection keeps across the thread handoff."""
        return self._generation

    @property
    def socket(self) -> socket.socket:
        """The client socket, for ``select``."""
        return self._sock

    @property
    def wants_write(self) -> bool:
        """Whether buffered bytes wait for the socket to become writable."""
        return self._writer.has_pending

    def receive(self) -> tuple[Message, ...]:
        """Read what the socket holds and return the complete messages in it.

        Raises:
            ConnectionEndedError: end of stream, a socket error, an oversized buffer,
                or a frame that cannot be decoded.
        """
        try:
            data = self._sock.recv(_RECV_BYTES)
        except (BlockingIOError, InterruptedError):
            return ()
        except OSError as exc:
            msg = f"read failed: {exc}"
            raise ConnectionEndedError(msg) from exc
        if not data:
            msg = "the client closed its end"
            raise ConnectionEndedError(msg)
        self._reader.feed(data)
        if self._reader.buffer_size > MAX_MESSAGE_SIZE + HEADER_SIZE:
            msg = "the client overran the frame buffer"
            raise ConnectionEndedError(msg)
        try:
            return tuple(self._reader.drain_typed(CLIENT_VOCABULARY))
        except ValueError as exc:
            msg = f"undecodable frame: {exc}"
            raise ConnectionEndedError(msg) from exc

    def send(self, message: Message, now: float) -> None:
        """Buffer ``message`` for this client and flush what the socket takes.

        Raises:
            ConnectionEndedError: the message cannot be encoded, the buffer is over
                its limit, or the socket failed.
        """
        try:
            frame = encode_message(message)
        except ValueError as exc:  # a reply over the frame maximum cannot be sent
            msg = f"reply cannot be encoded: {exc}"
            raise ConnectionEndedError(msg) from exc
        if not self._writer.append(frame, now):
            msg = "the client is not reading: its send buffer is full"
            raise ConnectionEndedError(msg)
        self.flush(now)

    def flush(self, now: float) -> None:
        """Send buffered bytes the socket will take; end the connection if stuck.

        Raises:
            ConnectionEndedError: the socket failed or no byte has left for too long.
        """
        try:
            self._writer.flush(self._sock, now)
        except OSError as exc:
            msg = f"write failed: {exc}"
            raise ConnectionEndedError(msg) from exc
        if self._writer.is_stuck(now):
            msg = "a reply was stuck for too long"
            raise ConnectionEndedError(msg)

    def seconds_until_stuck(self, now: float) -> float:
        """Return how long until buffered bytes count as stuck."""
        return self._writer.seconds_until_stuck(now)

    def close(self) -> None:
        """Close the socket."""
        self._sock.close()
