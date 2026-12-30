"""SocketLine -- the lock a dial's socket is taken under, and the bytes that move on it.

A dial's socket is read by one reader at a time and written by one writer at a time,
and a TLS socket forbids a read and a write at once, so both take this lock. Whether
a lock held by a writer is a wedge or merely a slow peer is judged by the one clock of
the bytes that move on the socket
(:class:`~punt_lux.kernel.progress_clock.ProgressClock`):
a wait for the lock, and the bounded write itself, are cut only after ``D`` with no
byte moving, and so is the keepalive's verdict. A peer that stops reading cannot wedge
a writer for ever: every write is one user-space bounded send
(:class:`~punt_lux.kernel.bounded_send.BoundedSend`) on a socket made
non-blocking for it.
``SO_SNDTIMEO`` bounds only the handshake's blocking send, which the dialers set
before the dial is handed over.

A direct link's :class:`~punt_lux.kernel.connection_timing.LinkPatience` stretches
the limits that end the dial, and no limit a caller waits under.
"""

from __future__ import annotations

import logging
import math
import select
import ssl
import threading
import time
from contextlib import contextmanager
from typing import TYPE_CHECKING, Literal, Self, final

from punt_lux.hub.lock_discipline import LockDiscipline
from punt_lux.kernel.bounded_send import BoundedSend, TornStreamError
from punt_lux.kernel.connection_timing import LinkPatience
from punt_lux.kernel.progress_clock import ProgressClock
from punt_lux.kernel.send_timeout import SCENE_WRITE_DEADLINE_SECONDS
from punt_lux.kernel.write_progress import WriteProgress
from punt_lux.trust.tcp_liveness import TcpLiveness

if TYPE_CHECKING:
    import socket
    from collections.abc import Callable, Generator

logger = logging.getLogger(__name__)

__all__ = ["SocketLine", "WriteWaiter"]

_TLS_RECORD = 16384

# Who waits on a write: no caller, a caller's request, or the dial's opening write,
# which is made under the lock every caller takes.
type WriteWaiter = Literal["nobody", "request", "opening"]


@final
class SocketLine:
    """One socket's lock, and the clock of the bytes that move on it."""

    _lock: threading.Lock
    _clock: ProgressClock  # any byte either way: what a wait measures silence by
    _heard: ProgressClock  # incoming bytes only: the keepalive's evidence of life
    _writing: bool  # a write holds the line now
    # PY-TS-14 OK: None until the operating system gives up on the peer; then its error.
    _abandoned: OSError | None
    # Since when, and to whom, a silence has been logged; None while none is.
    _quiet: tuple[float, str] | None
    _patience: LinkPatience
    _owed_since: Callable[[], float]  # when the oldest unanswered frame was written
    __slots__ = (
        "_abandoned",
        "_clock",
        "_heard",
        "_lock",
        "_owed_since",
        "_patience",
        "_quiet",
        "_writing",
    )

    def __new__(
        cls,
        patience: LinkPatience | None = None,  # None: local
        *,
        owed_since: Callable[[], float] = lambda: -math.inf,
    ) -> Self:
        self = super().__new__(cls)
        self._owed_since = owed_since
        self._patience = LinkPatience() if patience is None else patience
        self._lock = threading.Lock()
        self._clock = ProgressClock()
        self._heard = ProgressClock()
        self._writing = False
        self._abandoned = None
        self._quiet = None
        return self

    @staticmethod
    def readable(sock: socket.socket, timeout: float) -> bool:
        """Wait up to ``timeout`` for ``sock`` to be readable; whether it is.

        Fails first if the caller holds a store lock: a wait made under it breaks the
        rule on a quiet socket as on a busy one.
        """
        LockDiscipline.forbid_store("the dial socket lock")
        readable, _, _ = select.select([sock], [], [], timeout)
        return bool(readable)

    @contextmanager
    def reading(self) -> Generator[None]:
        """Hold the lock for a read, waiting as long as it takes."""
        LockDiscipline.forbid_store("the dial socket lock")
        with self._lock:
            yield

    @contextmanager
    def draining(self, timeout: float) -> Generator[bool]:
        """Hold the lock if it is free within ``timeout`` seconds; say whether it is."""
        LockDiscipline.forbid_store("the dial socket lock")
        free = self._lock.acquire(timeout=timeout)
        try:
            yield free
        finally:
            if free:
                self._lock.release()

    @contextmanager
    def writing(self, waiter: WriteWaiter = "nobody") -> Generator[bool]:
        """Hold the lock for a write; ``False`` if no byte moves for ``D`` meanwhile.

        A write nobody waits on is given the link's patience instead of ``D``.

        The wait is re-armed by progress: a lock held by a writer that keeps moving
        bytes is waited for, since that peer is alive, and only silence ends the wait.
        The silence is measured from the later of the last byte and the moment this
        wait began, so a line that was idle before is not refused at once; taking the
        lock is no progress.
        """
        LockDiscipline.forbid_store("the dial socket lock")
        free = self._acquire_unless_silent(self._limit(waiter, caller_waits=True))
        if free:  # a waiter turned away must not clear the holder's mark
            self._writing = True
        try:
            yield free
        finally:
            if free:
                self._writing = False
                self._lock.release()

    def moved(self) -> None:
        """Note that application data came in: the display is moving."""
        self._clock.moved()
        self._heard.moved()
        if (quiet := self._quiet) is not None:
            self._quiet = None
            since, endpoint = quiet
            logger.info(
                "something came back over the direct link to %s after %.1f s",
                endpoint,
                time.monotonic() - since,
            )

    def watch_for_quiet(self, endpoint: str) -> None:
        """Log once when a direct link owes an answer and nothing has come back.

        Silent is for as long as would end a local link, counted while a write makes
        no progress, or since the later of the last incoming byte and the oldest
        unanswered frame.
        """
        window = SCENE_WRITE_DEADLINE_SECONDS
        if not self._patience.is_patient or self._quiet is not None:
            return
        if self._heard.progressed_within(window):
            return
        since = self._heard.expires_at(0.0)
        if self._writing:
            if self._clock.progressed_within(window):
                return
        else:
            owed = self._owed_since()
            if owed == -math.inf or time.monotonic() - owed < window:
                return
            since = max(since, owed)
        self._quiet = (since, endpoint)
        logger.warning(
            "nothing has come back over the direct link to %s for %.1f s",
            endpoint,
            time.monotonic() - since,
        )

    def is_progressing(self) -> bool:
        """Report whether recent traffic or continued write progress precludes timeout.

        A write that completed proves only that the kernel took its bytes, and the
        lock being taken proves nothing. A write still progressing is the write's own
        no-progress deadline to judge, so a slow but healthy display is not dropped
        under it; a stalled one ends the dial within ``D`` all the same.
        """
        window = SCENE_WRITE_DEADLINE_SECONDS
        return self._heard.progressed_within(window) or (
            self._writing and self._clock.progressed_within(window)
        )

    def silent_for(self) -> bool:
        """Whether the link has been silent for as long as ends it.

        The stuck test for a dial with frames unanswered. A completed write proves
        nothing about the display, so on a local link this reads the clock of every
        byte, the write's own included: a slow write is never silent while it moves,
        and a frame written to an idle dial restarts the clock at its last byte.

        A direct link's small writes go on landing in the system's buffer while the
        far end is gone, so there silence runs from the later of the last incoming
        byte and the write of the oldest unanswered frame: a long write is not held
        against the display, and later writes cannot put the verdict off. A write in
        progress is judged by its own no-progress limit alone.
        """
        window = SCENE_WRITE_DEADLINE_SECONDS
        if not self._patience.is_patient:
            return not self._clock.progressed_within(window)
        if self._writing:
            return False
        patience = self._patience.stretch(window)
        return not (
            self._heard.progressed_within(patience)
            or time.monotonic() - self._owed_since() < patience
        )

    def is_worth_waiting(self, waiter: WriteWaiter = "request") -> bool:
        """Whether a caller refused now should leave the dial for the link to judge."""
        return (
            waiter == "request" and self._patience.is_patient and not self.silent_for()
        )

    def takes_writes(self, sock: socket.socket, waiter: WriteWaiter) -> bool:
        """Whether a frame may be started on ``sock`` for ``waiter``.

        A patient link's send may outlast what a caller waits, and a TLS write once
        begun cannot be given up, so a caller's frame waits ``D`` for the socket to
        take bytes before its first one.
        """
        if waiter != "request" or not self._patience.is_patient:
            return True
        _, writable, _ = select.select([], [sock], [], SCENE_WRITE_DEADLINE_SECONDS)
        return bool(writable)

    def room_verdict(self, waiter: WriteWaiter) -> Callable[[], bool]:
        """Return the test that ends ``waiter``'s wait for room in a full ledger."""
        if waiter != "request" or not self._patience.is_patient:
            return self.silent_for
        window = SCENE_WRITE_DEADLINE_SECONDS
        due = time.monotonic() + window
        return lambda: (
            self.silent_for()
            or (time.monotonic() >= due and not self._heard.progressed_within(window))
        )

    def accept_wait(self, timeout: float) -> float:
        """Stretch a wait for accepts that no caller is behind."""
        return self._patience.stretch(timeout)

    @property
    def abandoned(self) -> bool:
        """Whether the operating system gave up on the peer of this socket.

        The socket reports that error once, to whoever asks first, and afterwards
        reads as ended: without this the next to look would blame the display.
        """
        return self._abandoned is not None

    def note_failure(self, exc: OSError) -> None:
        """Remember a failure of the socket that was the operating system's verdict."""
        if TcpLiveness.gave_up(exc):
            self._abandoned = exc

    def report_silence(self, endpoint: str) -> None:
        """Say that a direct link was ended for silence, after how long, and on what."""
        if self._patience.is_patient:
            error = self._abandoned
            logger.warning(
                "ended the direct link to %s: nothing came back for %.1f s%s",
                endpoint,
                time.monotonic() - self._heard.expires_at(0.0),
                "" if error is None else f" ({error})",
            )

    def send(
        self, sock: socket.socket, wire: bytes, waiter: WriteWaiter = "nobody"
    ) -> None:
        """Write all of ``wire``, unless no byte moves for too long; lock held.

        Its bytes keep the write's own deadline alive, and make a wait for the line
        wait on; they do not count as the display speaking.
        """
        progress = WriteProgress(self._clock)
        limit = self._limit(waiter, caller_waits=False)
        # A TLS send reports nothing until all it was given is out, so a long frame
        # handed over whole would look motionless: hand it over a record at a time.
        piece = _TLS_RECORD if isinstance(sock, ssl.SSLSocket) else len(wire)
        for start in range(0, len(wire), max(piece, 1)):
            try:
                BoundedSend().send_while_progressing(
                    sock, wire[start : start + piece], progress, limit
                )
            except BlockingIOError:
                if not start:
                    raise
                msg = "send deadline hit after a partial write; stream torn"
                raise TornStreamError(msg) from None
            except OSError as exc:
                self.note_failure(exc)
                raise

    def _limit(self, waiter: WriteWaiter, *, caller_waits: bool) -> float:
        """Return the no-progress limit of one step of ``waiter``'s write."""
        window = SCENE_WRITE_DEADLINE_SECONDS
        short = waiter == "opening" or (waiter == "request" and caller_waits)
        return window if short else self._patience.stretch(window)

    def _acquire_unless_silent(self, window: float) -> bool:
        began = time.monotonic()
        while True:
            due = max(self._clock.expires_at(window), began + window)
            if self._lock.acquire(timeout=max(due - time.monotonic(), 0.0)):
                return True
            if time.monotonic() >= max(self._clock.expires_at(window), began + window):
                return False
