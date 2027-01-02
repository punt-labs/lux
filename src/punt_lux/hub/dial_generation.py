"""DialGeneration -- one dial's socket, and everything that belongs to it alone.

A dial makes a generation; nothing of an earlier one is carried over. It owns the
socket (:class:`~punt_lux.hub.dial_socket.DialSocket`: what the display says),
the writer that shares its line (:class:`~punt_lux.hub.dial_writer.DialWriter`)
and the sink of replies it is owed, which a write registers in (the accept every
frame is owed, the reply a ping or query waits for). Whoever holds a generation reads
and writes *its* socket and settles *its* sink, so a thread that outlives a redial
can never touch the new dial's bytes or waiters.

Lock order: the socket lock (:class:`~punt_lux.hub.socket_line.SocketLine`) is
held across one write, and the ledger entry the write makes, which takes the sink's
lock, the leaf, or across one ``recv``. An end, a settlement and ``shut`` take
neither: shutdown is what releases a sender blocked in a send while it holds the
socket lock. The sink's lock is never held while taking the socket lock.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.connection_closed import (
    ConnectionClosedError,
    HubRetiredError,
    UnresponsiveError,
)
from punt_lux.hub.dial_identity import DialIdentity
from punt_lux.hub.dial_ref import DisplayProcess
from punt_lux.hub.dial_socket import DialSocket, Vitals
from punt_lux.hub.reply_sink import ReplySink
from punt_lux.kernel.bounded_send import TornStreamError
from punt_lux.kernel.tracing import trace
from punt_lux.wire.model import ConnectMessage, HubManifestMessage, PingMessage
from punt_lux.wire.model.hub_id import HubId

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from punt_lux.hub.connection_closed import RetireCause
    from punt_lux.hub.dial_writer import DialWriter
    from punt_lux.hub.drain_result import Drained
    from punt_lux.hub.generation_ref import GenerationRef
    from punt_lux.hub.handshake_outcome import HandshakeResult
    from punt_lux.hub.mesh.introduction_feedback import IntroductionFeedback
    from punt_lux.hub.mesh.roster_handoff import RosterSession
    from punt_lux.hub.pending import Pending
    from punt_lux.hub.settlement import Settlement
    from punt_lux.hub.socket_line import WriteWaiter
    from punt_lux.wire.mesh.roster import MeshRoster
    from punt_lux.wire.model import (
        AcceptedMessage,
        Message,
        PongMessage,
        QueryRequest,
        QueryResponse,
        ReadyMessage,
    )

__all__ = ["DialEnds", "DialGeneration"]


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class DialEnds:
    """What a dial reports to whoever holds the current dial.

    ``retire`` ends it for a reason of the Hub's; ``by_writer`` is a failed write's
    report, which records its cause only when nothing is ending the dial already.
    The two callables have one signature, so they are named at every construction.
    """

    retire: Callable[[DialGeneration, RetireCause], bool]
    by_writer: Callable[[DialGeneration, RetireCause], bool]
    content_accepted: Callable[[], None] = lambda: None


@final
class DialGeneration:
    """One dialed socket and the replies it is owed."""

    _sink: ReplySink
    _mesh: RosterSession | None
    _feedback: IntroductionFeedback | None
    _socket: DialSocket
    _writer: DialWriter
    # The identity every failure names this dial by: one per dial, equal to itself.
    _identity: DialIdentity
    # Reports this dial's own breakage to whoever holds the current dial.
    _ends: DialEnds
    _process: DisplayProcess  # read while the socket is open, once
    __slots__ = (
        "_ends",
        "_feedback",
        "_identity",
        "_mesh",
        "_process",
        "_sink",
        "_socket",
        "_writer",
    )

    def __new__(
        cls,
        dial: HandshakeResult,
        ends: DialEnds,
    ) -> Self:
        self = super().__new__(cls)
        self._ends = ends
        self._mesh = dial.mesh
        self._feedback = dial.feedback
        self._process = DisplayProcess.behind(dial.sock)
        self._sink = ReplySink(ends.content_accepted)
        self._identity = DialIdentity.for_generation(self)
        self._socket = DialSocket(dial, self._sink, require_open=self._require_open)
        self._writer = self._socket.writer(self._write_failed)
        return self

    @property
    def connection_id(self) -> str:
        """Name this dial within this Hub process lifetime."""
        return self._identity.name

    @property
    def process(self) -> DisplayProcess:
        """The Display process this dial reached."""
        return self._process

    @property
    def unaccepted(self) -> int:
        """How many frames the display has not yet answered: the bound on its sink."""
        return self._sink.unaccepted

    @property
    def endpoint(self) -> str:
        """The label of the display this dial reached, for logs only."""
        return self._socket.endpoint

    def vitals(self) -> Vitals:
        """Whether this dial is moving bytes, silent for ``D``, or stuck."""
        return self._socket.vitals()

    @property
    def is_tls(self) -> bool:
        """Whether this dial's socket is TLS: the cross-host transport."""
        return self._socket.is_tls

    @property
    def ref(self) -> GenerationRef:
        """A name for this dial that confers no power over it: what a failure names."""
        return self._identity.reference

    @property
    def ready(self) -> ReadyMessage:
        """The ``ReadyMessage`` the handshake received."""
        return self._socket.ready

    @property
    # PY-TS-14 OK: None while nothing ends the dial: no cause, no Hub request.
    def closing(self) -> RetireCause | None:
        """Who is ending this dial: the cause recorded, else ``hub`` once asked."""
        return self._sink.closing

    @property
    def is_closed(self) -> bool:
        """Whether this dial is being ended: nothing more is written to it.

        True once a cause is recorded and once the Hub has asked to end it.
        """
        return self._sink.closing is not None

    def end(self, cause: RetireCause) -> bool:
        """Record who ended this dial, first cause wins; whether this call did.

        Writes are refused and waiters fail, but the ledger is left alone and an accept
        the display already sent is still applied, so the reader can read it before
        the dial is settled.
        """
        return self._reported(cause, won=self._sink.end(cause))

    def end_by_writer(self, cause: RetireCause) -> bool:
        """Record the cause of a failed write unless the dial is already ending.

        The check and the record are one step, so a Hub request landing between a
        write's failure and its record is never overwritten by the write's cause.
        """
        return self._reported(cause, won=self._sink.end_by_writer(cause))

    def may_yet_answer(self) -> bool:
        """Whether an unanswered request leaves a direct link within its patience."""
        return self._socket.line.is_worth_waiting()

    def accept_wait(self, timeout: float) -> float:
        """Stretch a wait for accepts to the link's patience; no caller may hold it."""
        return self._socket.line.accept_wait(timeout)

    def request_hub(self) -> bool:
        """Ask for the Hub's end of this dial; whether this call asked first.

        Refuses writes and fails waiters at once, like :meth:`end`, but records no
        cause: whether the display is already dead is for the reader that settles the
        dial to find out (:meth:`decide`).
        """
        return self._sink.request_hub()

    def decide(self, *, saw_end: bool) -> RetireCause:
        """Fix the cause of this dial's end: the first recorded, else what was seen.

        ``saw_end`` is the end of the stream a drain found. See
        :meth:`ReplySink.decide <punt_lux.hub.reply_sink.ReplySink.decide>`.
        """
        if self._socket.line.abandoned:
            self.end("unresponsive")  # what was seen is what that left behind
        return self._sink.decide(saw_end=saw_end)

    def failure_cause(self, exc: BaseException) -> RetireCause:
        """Say who a failed read or write of this dial's socket was the doing of.

        A write that hit its deadline, or an end the operating system declared for
        want of an answer, leaves a display that may be alive; anything else the
        socket reports is the display's.
        """
        if isinstance(exc, BlockingIOError | TornStreamError):
            return "unresponsive"
        return "unresponsive" if self._socket.line.abandoned else "display"

    @property
    # PY-TS-14 OK: None until a cause is recorded or decided: the dial may be open.
    def ended(self) -> RetireCause | None:
        """The first cause recorded for this dial's end; ``None`` while none is."""
        return self._sink.ended

    @property
    def is_settled(self) -> bool:
        """Whether this dial's ledger has been captured: it delivers nothing more."""
        return self._sink.captured

    def await_settled(self, timeout: float) -> bool:
        """Wait up to ``timeout`` for this dial to be settled; whether it was."""
        return self._sink.await_captured(timeout)

    def mark_closed(self, cause: RetireCause) -> Settlement:
        """Capture this dial's ledger, ending it with ``cause`` if nothing had.

        Called under the connection's state lock, so it takes no I/O. The cause that
        stands is the first one recorded. Releasing the socket is :meth:`shut`'s job,
        outside the lock.
        """
        self._sink.end(cause)
        return self._sink.capture()

    @trace
    def send(self, msg: Message) -> None:
        """Write ``msg``; a write that raises ends this dial before the caller sees.

        A frame is owed an accept all the same once written; a dial that began ending
        during the write still raises, so the caller learns it.
        """
        # A dial's opening write is made under the lock every caller takes.
        waiter: WriteWaiter = (
            "opening" if isinstance(msg, HubManifestMessage) else "nobody"
        )
        self._writer.write(msg, lambda: None, lambda _: None, waiter=waiter)

    @trace
    def send_ping(self, ts: float) -> Pending[float, PongMessage]:
        """Register the ping in flight, then write it; one step under the lock."""
        return self._writer.write(
            PingMessage(ts=ts),
            lambda: self._sink.expect_pong(ts),
            lambda pending: pending,
            waiter="request",
        )

    @trace
    def send_query(self, request: QueryRequest) -> Pending[int, QueryResponse]:
        """Register the query in flight, then write it; one step under the lock."""
        return self._writer.write(
            request,
            lambda: self._sink.expect_query(request.id),
            lambda pending: pending,
            waiter="request",
        )

    # PY-TS-14 OK: None is the timeout; an end of the dial raises instead.
    def await_reply[R: Message](
        self, pending: Pending[object, R], timeout: float
    ) -> R | None:
        """Wait up to ``timeout`` for ``pending``'s reply; ``None`` on time.

        Raises the error this dial's end reports, the moment it ends.
        """
        try:
            return self._sink.await_reply(pending, timeout)
        except ConnectionClosedError as exc:
            raise self.closed_error() from exc

    def answered(self, pending: Pending[object, Message]) -> bool:
        """Whether ``pending``'s reply has arrived and is waiting to be taken."""
        return self._sink.answered(pending)

    # PY-TS-14 OK: None is a ledger already empty: there is nothing to wait for.
    def expect_drained(self) -> Pending[None, AcceptedMessage] | None:
        """Register a wait for every frame here to be accepted; ``None`` if so."""
        return self._sink.expect_drained()

    def abandon(self, pending: Pending[object, Message]) -> None:
        """Stop waiting for ``pending``: a late reply is dropped, never kept."""
        self._sink.abandon(pending)

    def deliver(self, msg: Message) -> None:
        """Hand a reply read from this dial to the request it answers.

        Raises ``ReplyOutOfOrderError`` for one that matches nothing owed.
        """
        self._sink.deliver(msg)

    # PY-TS-14 OK: None is the one normal non-answer: nothing arrived in time.
    def poll_chunk(self, timeout: float) -> bytes | None:
        """Wait up to ``timeout`` for the display to say something, and read it.

        ``None`` is the one normal non-answer: nothing arrived in time. A display that
        closed the stream, or a dial ended under the wait, raises the dial's error.
        """
        self._require_open()
        try:
            return self._socket.poll(timeout)
        except ConnectionClosedError:
            raise
        except (OSError, ValueError) as exc:
            if self.is_closed:  # the fd went away under the wait: our own retirement
                raise self.closed_error() from exc
            raise

    def drain(self) -> Drained:
        """Take what the socket already holds without waiting, and say if it ended."""
        return self._socket.drain()

    def messages(self, chunk: bytes) -> Iterator[Message]:
        """Feed chunk to this dial's frame buffer; yield each message it completes."""
        return self._socket.messages(chunk)

    def head(self, count: int) -> bytes:
        """Return up to ``count`` unread bytes from this dial's frame buffer."""
        return self._socket.head(count)

    def announce_mesh(self, session: RosterSession, name: str) -> None:
        """Replace this dial's roster receiver before sending the numbered update."""
        if not self.is_tls or not self._active():
            raise ConnectionError("Display TLS unavailable")
        previous, self._mesh = self._mesh, session
        if previous:
            previous.close()
        choice = session.declaration
        self.send(
            ConnectMessage(
                name,
                "hub",
                HubId.current().wire_token,
                hub_instance_id=choice.peer.instance_id,
                mesh=choice,
            )
        )

    def introduce(self, roster: MeshRoster) -> None:
        """Accept introductions only from a live participating TLS dial."""
        session = self._mesh
        if session and self.is_tls and self._active():
            choice = session.declaration
            if (
                self._feedback
                and choice.action == "join"
                and roster.layout_id == choice.layout_id
                and choice.peer in roster.peers
            ):
                self._feedback.receive(choice, "")
            session.submit(roster, self._active)

    def refused_mesh(self, reason: str) -> None:
        """Wake the consent publisher without retiring a healthy scene dial."""
        session = self._mesh
        if session and self._feedback and self.is_tls and self._active():
            self._feedback.receive(session.declaration, reason)

    def _active(self) -> bool:
        return not self.is_closed and not self.is_settled

    def shut(self) -> None:
        """Release the socket; idempotent, never under ``st``.

        It records no end at all: a Hub end records nothing, and the ledger is taken by
        :meth:`mark_closed` and by nothing here. ``shutdown`` wakes a reader in ``recv``
        and a writer in a send; then ``close``. On TLS it is the raw socket's:
        ``unwrap`` blocks on a peer that has stopped reading.
        """
        self._socket.close()
        if self._mesh:
            self._mesh.close()

    def _reported(self, cause: RetireCause, *, won: bool) -> bool:
        """Log an end for silence, once, by whoever recorded it; return ``won``."""
        if won and cause == "unresponsive":
            self._socket.line.report_silence(self.endpoint)
        return won

    def _write_failed(self, exc: BaseException) -> None:
        """End the dial a failed write left half-written, unless someone already had.

        :meth:`failure_cause` says whose doing a socket failure was. Anything else
        that stopped a write is the Hub's, and is a request, not a recorded cause. A
        dial whose cause is already recorded (``shut`` wakes a writer blocked in a
        send on purpose) was ended by whoever's cause it carries: the writer
        reports that cause, never the socket error the ending itself produced. A
        writer that loses the record to one landing after the check reports the
        winner's cause too, and a writer whose own record stands raises its closed
        error as well: the caller dispatches on what ended the dial, not on which
        socket call said so.

        A closed descriptor (``ValueError`` from a socket call after the dial's own
        capture shut it) on a dial that is ending is that race, not a failure of the
        Hub's: it is reported as the dial's closed error too.
        """
        if not isinstance(exc, OSError):
            if isinstance(exc, ValueError) and self._sink.closing is not None:
                raise self.closed_error() from exc
            self._ends.retire(self, "hub")
            return
        cause = self.failure_cause(exc)
        # A dial already ended, or that the Hub asked to end, records nothing here: the
        # settle decides by what it observes (a queued end of file is the display's).
        self._ends.by_writer(self, cause)
        closing = self._sink.closing
        if closing is not None:  # none is a dial the connection no longer holds
            raise self._error_for(closing, self.endpoint) from exc

    def _require_open(self) -> None:
        if self._sink.closing is not None:
            raise self.closed_error()

    def closed_error(self) -> ConnectionClosedError:
        """Describe the retired dial and the party that ended it.

        A plain :class:`ConnectionClosedError` when the display ended it,
        :class:`UnresponsiveError` when the Hub gave up on its silence, and
        :class:`HubRetiredError` when the Hub ended it by its own policy (or has asked
        to, with nothing yet decided); only that last changes what recovery does (it
        redials without treating it as a death). ``ValueError`` for a dial still open.
        """
        return self._error_for(self._sink.closing, self.endpoint)

    @staticmethod
    # PY-TS-14 OK: None is a dial nothing has ended or asked to end: still open.
    def _error_for(ended: RetireCause | None, endpoint: str) -> ConnectionClosedError:
        if ended is None:
            msg = f"the connection to {endpoint} is still open"
            raise ValueError(msg)
        msg = f"the connection to {endpoint} was closed"
        if ended == "unresponsive":
            return UnresponsiveError(msg)
        error = ConnectionClosedError if ended == "display" else HubRetiredError
        return error(msg)
