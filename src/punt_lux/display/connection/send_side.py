"""SendSide -- the bytes going to one client: buffer, socket and offer marks."""

from __future__ import annotations

import socket
import ssl
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.connection.connection_ended_error import ConnectionEndedError
from punt_lux.display.connection.delivery_report import InteractionOutcome
from punt_lux.display.connection.frame_marks import FrameMarks
from punt_lux.wire.model import encode_message

if TYPE_CHECKING:
    from punt_lux.display.connection.client_writer import ClientWriter
    from punt_lux.display.connection.delivery_report import Delivery
    from punt_lux.wire.model import Message

__all__ = ["SendSide"]


@final
class SendSide:
    """Buffers what goes to one client and flushes what its socket takes.

    Each method that touches the socket raises ``ConnectionEndedError`` when the
    connection can go on no longer.
    """

    _sock: socket.socket
    _writer: ClientWriter
    _marks: FrameMarks
    __slots__ = ("_marks", "_sock", "_writer")

    def __new__(cls, sock: socket.socket, writer: ClientWriter) -> Self:
        self = super().__new__(cls)
        self._sock = sock
        self._writer = writer
        self._marks = FrameMarks()
        return self

    @property
    def socket(self) -> socket.socket:
        """The client socket, for ``select``."""
        return self._sock

    @property
    def has_pending(self) -> bool:
        """Whether buffered bytes wait for the socket to be writable."""
        return self._writer.pending_bytes > 0

    def send(self, message: Message, now: float) -> None:
        """Buffer ``message`` and flush what the socket takes.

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
        self._marks.appended(len(frame))
        self.flush(now)

    def offer(self, key: int, message: Message, now: float) -> bool:
        """Buffer an interaction under ``key``; ``False`` when the buffer is full.

        Unlike a reply, an interaction the client cannot take is not fatal: its
        sender holds it and offers it again. The frame has *left* once every byte of
        it has gone to the socket; ``outcomes`` reports that.

        Raises:
            ConnectionEndedError: the socket failed.
        """
        frame = encode_message(message)
        if not self._writer.append(frame, now):
            return False
        self._marks.appended(len(frame))
        self._marks.mark(key)
        self.flush(now)
        return True

    def outcomes(self, *, is_closing: bool = False) -> tuple[InteractionOutcome, ...]:
        """Return what became of the offered interactions since the last call.

        Those whose bytes have all left are ``sent``. A closing client also reports
        every one still buffered as ``deferred``: its bytes never will leave, and
        the Hub may reconnect.
        """
        sent = self._outcomes(self._marks.take_left(self._writer.pending_bytes), "sent")
        if not is_closing:
            return sent
        return sent + self._outcomes(self._marks.take_all(), "deferred")

    @staticmethod
    def _outcomes(
        keys: tuple[int, ...], delivery: Delivery
    ) -> tuple[InteractionOutcome, ...]:
        return tuple(InteractionOutcome(key, delivery) for key in keys)

    def flush(self, now: float) -> None:
        """Send buffered bytes the socket will take; end the connection if stuck.

        Raises:
            ConnectionEndedError: the socket failed or no byte has left for too long.
        """
        try:
            self._writer.flush(self._sock, now)
        except (ssl.SSLWantReadError, ssl.SSLWantWriteError):
            return  # TLS needs another event first; the loop retries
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
