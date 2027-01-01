"""ClientConnection -- one accepted client: its socket, reader and writer."""

from __future__ import annotations

import socket
from functools import partial
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.connection.client_writer import ClientWriter
from punt_lux.display.connection.connection_ended_error import ConnectionEndedError
from punt_lux.display.connection.frame_acceptance import FrameAcceptance
from punt_lux.display.connection.received import Received
from punt_lux.display.connection.record_reader import RecordReader
from punt_lux.display.connection.send_side import SendSide
from punt_lux.display.connection.stream_ended_error import StreamEndedError
from punt_lux.wire.model import FrameReader

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.display.connection.delivery_report import InteractionOutcome
    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.wire.model import Message

__all__ = ["ClientConnection"]


@final
class ClientConnection:
    """A client the connection thread accepted.

    ``receive`` and ``send`` never block. Each raises ``ConnectionEndedError`` when
    the connection can go on no longer, so the loop ends it in one place. Every
    frame read is answered (accepted or rejected) before it is returned.
    """

    _generation: ClientGeneration
    _acceptance: FrameAcceptance
    _records: RecordReader
    _outgoing: SendSide
    __slots__ = (
        "_acceptance",
        "_generation",
        "_outgoing",
        "_records",
    )

    def __new__(
        cls,
        generation: ClientGeneration,
        sock: socket.socket,
        writer: ClientWriter,
        *,
        is_hub: Callable[[], bool],
        record_error: ErrorRecorder,
    ) -> Self:
        self = super().__new__(cls)
        self._generation = generation
        sock.settimeout(0.0)
        reader = FrameReader()
        self._acceptance = FrameAcceptance(
            reader, is_hub=is_hub, record_error=record_error
        )
        self._records = RecordReader(sock, reader)
        self._outgoing = SendSide(sock, writer)
        return self

    @classmethod
    def accepted(
        cls,
        generation: ClientGeneration,
        sock: socket.socket,
        identified: Callable[[ClientGeneration], bool],
        record_error: ErrorRecorder,
    ) -> Self:
        """Bind one accepted socket to its writer and identity predicate."""
        return cls(
            generation,
            sock,
            ClientWriter.serving(sock),
            is_hub=partial(identified, generation),
            record_error=record_error,
        )

    @property
    def generation(self) -> ClientGeneration:
        """The name this connection keeps across the thread handoff."""
        return self._generation

    @property
    def socket(self) -> socket.socket:
        """The client socket, for ``select``."""
        return self._outgoing.socket

    @property
    def wants_write(self) -> bool:
        """Whether buffered bytes, or a TLS read, wait for the socket to be writable."""
        return self._outgoing.has_pending or self._records.is_wanting_write

    def receive(self, now: float) -> Received:
        """Read what the socket holds, answer each frame, return those to handle.

        Raises:
            ConnectionEndedError: end of stream, a socket error, or an oversized
                buffer. A frame that cannot be accepted ends the connection after
                its rejection, through ``Received.end``.
        """
        try:
            self._records.read()
        except StreamEndedError as exc:
            raise ConnectionEndedError(str(exc)) from exc
        acceptance = self._acceptance.read()
        for answer in acceptance.answers:
            self.send(answer, now)
        return Received(acceptance.messages, acceptance.end)

    def send(self, message: Message, now: float) -> None:
        """Buffer ``message`` for this client and flush what the socket takes.

        Raises:
            ConnectionEndedError: the message cannot be encoded, the buffer is over
                its limit, or the socket failed.
        """
        self._outgoing.send(message, now)

    def offer(self, key: int, message: Message, now: float) -> bool:
        """Buffer an interaction under ``key``; ``False`` when the buffer is full.

        Raises:
            ConnectionEndedError: the socket failed.
        """
        return self._outgoing.offer(key, message, now)

    def outcomes(self, *, is_closing: bool = False) -> tuple[InteractionOutcome, ...]:
        """Return what became of the offered interactions since the last call."""
        return self._outgoing.outcomes(is_closing=is_closing)

    def flush(self, now: float) -> None:
        """Send buffered bytes the socket will take; end the connection if stuck.

        Raises:
            ConnectionEndedError: the socket failed or no byte has left for too long.
        """
        self._outgoing.flush(now)

    def seconds_until_stuck(self, now: float) -> float:
        """Return how long until buffered bytes count as stuck."""
        return self._outgoing.seconds_until_stuck(now)

    def close(self) -> None:
        """Close the socket."""
        self._outgoing.close()
