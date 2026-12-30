"""DialWriter -- one write to a dial's socket, under its line, or the dial is failed.

A write is bookkeeping around a bounded send: the wait for the display to have room for
another unanswered frame, the frame's number, what must be registered before the first
byte, the send itself, and what follows the last byte under the same lock hold. A write
that raises from the first byte on may have left half a frame on the wire, so the dial
is told, after the lock is released; the dial, not this object, decides who ended it and
whether the failure is the display's.
"""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.accept_ledger import Unaccepted
from punt_lux.hub.display_busy import DisplayBusyError
from punt_lux.wire.model import encode_message

if TYPE_CHECKING:
    import socket
    from collections.abc import Callable

    from punt_lux.hub.socket_line import SocketLine, WriteWaiter
    from punt_lux.wire.model import Message

__all__ = ["DialWriter"]


@final
class DialWriter:
    """Writes to one dial's socket, one at a time."""

    _sock: socket.socket
    _line: SocketLine
    _require_open: Callable[[], None]
    _room: Callable[[WriteWaiter], bool]
    _enter: Callable[[Unaccepted], None]
    _failed: Callable[[BaseException], None]
    _next_seq: int  # the number the next frame carries; moved only under the line
    __slots__ = (
        "_enter",
        "_failed",
        "_line",
        "_next_seq",
        "_require_open",
        "_room",
        "_sock",
    )

    def __new__(
        cls,
        sock: socket.socket,
        line: SocketLine,
        *,
        require_open: Callable[[], None],
        room: Callable[[WriteWaiter], bool],
        enter: Callable[[Unaccepted], None],
        failed: Callable[[BaseException], None],
        first_seq: int,
    ) -> Self:
        self = super().__new__(cls)
        self._sock = sock
        self._line = line
        self._require_open = require_open
        self._room = room
        self._enter = enter
        self._failed = failed
        self._next_seq = first_seq
        return self

    def write[P, R](
        self,
        msg: Message,
        prepare: Callable[[], P],
        finish: Callable[[P], R],
        *,
        waiter: WriteWaiter = "nobody",
    ) -> R:
        """Write ``msg`` numbered, under the socket lock, unless silent for ``D``.

        ``waiter`` says who waits on this write; a direct link's limits differ by it,
        and a caller's frame it cannot take yet is refused as
        :class:`~punt_lux.hub.display_busy.DisplayBusyError` with the dial kept.

        The wait for room comes first, with no lock held: a writer that waited for an
        accept while holding the line would deadlock the reader that delivers it. A
        display that leaves the ledger full and silent for ``D`` ends the dial as
        unresponsive. The frame's number is taken under the line and advances only
        once it has encoded and ``prepare`` has accepted, so a frame that was never
        written leaves no gap.

        ``prepare`` is the bookkeeping that precedes the first byte (registering the
        reply owed): if it refuses, nothing was written and nothing is ended.
        ``finish`` is what follows the last byte, under the same lock hold, after the
        frame's ledger entry is made: the ticket handed back. Anything raised
        from the first byte on, a ``BaseException`` included, may have left a partial
        frame on the wire, so the dial is told.

        The same user-space bounded send on either transport, because ``SO_SNDTIMEO``
        does not bound a TLS write: the socket is made non-blocking for the write alone.
        The bound is ``D`` of *no progress*, not ``D`` of elapsed time: every byte that
        moves on the socket, the write's own included, restarts it, for the wait for
        the lock as for the write. A write that keeps moving bytes is never cut short;
        one that has moved none for ``D``, or a lock still held with no byte moving for
        ``D``, ends the dial as unresponsive. The socket lock is held, so nothing reads
        meanwhile.
        """
        if not self._room(waiter):
            exc = self._refusal(waiter)
            if isinstance(exc, OSError):
                self._failed(exc)  # a silent dial with the ledger full is ended
            raise exc
        result = self._write_locked(msg, prepare, finish, waiter)
        # Owed an accept all the same; a dial that began ending during the write
        # still raises, outside the lock, so the caller learns it.
        self._require_open()
        return result

    def _write_locked[P, R](
        self,
        msg: Message,
        prepare: Callable[[], P],
        finish: Callable[[P], R],
        waiter: WriteWaiter,
    ) -> R:
        """Send ``msg`` numbered under the line, telling the dial of a failure."""
        # Told when the first byte may have gone, and for a lock held silent for D:
        # the dial is told after the lock is let go, and it decides who ended it.
        tell_dial = False
        try:
            with self._line.writing(waiter) as free:
                if free:
                    self._require_open()
                if not (free and self._line.takes_writes(self._sock, waiter)):
                    exc = self._refusal(waiter)
                    tell_dial = isinstance(exc, OSError)
                    raise exc
                seq = self._next_seq
                wire = encode_message(msg, seq)
                prepared = prepare()
                self._next_seq = seq + 1
                tell_dial = True
                self._send(wire, waiter)
                self._enter(Unaccepted.of(seq, msg))
                return finish(prepared)
        except BaseException as exc:
            if tell_dial:
                self._failed(exc)
            raise

    def _send(self, wire: bytes, waiter: WriteWaiter) -> None:
        """Send ``wire`` bounded by progress, the socket non-blocking for this alone."""
        self._sock.settimeout(0.0)
        try:
            self._line.send(self._sock, wire, waiter)
        finally:
            with contextlib.suppress(OSError):  # closed by its own capture
                self._sock.settimeout(None)

    def _refusal(self, waiter: WriteWaiter) -> BlockingIOError | DisplayBusyError:
        """Return the refusal of a write the dial could not take in time."""
        msg = "the dial's socket was not free in time"
        if self._line.is_worth_waiting(waiter):
            return DisplayBusyError(msg)
        return BlockingIOError(msg)
