"""ConnectionLoop -- the select loop that serves every client socket."""

from __future__ import annotations

import functools
import logging
import selectors
import socket
import time
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.connection.client_connection import ClientConnection
from punt_lux.display.connection.client_generation import GenerationMint
from punt_lux.display.connection.client_writer import ClientWriter
from punt_lux.display.connection.connection_ended_error import ConnectionEndedError
from punt_lux.display.connection.delivery_report import (
    DeliveryReport,
    InteractionOutcome,
)
from punt_lux.display.connection.loop_waker import LoopWaker
from punt_lux.display.connection.mesh_introductions import MeshIntroductions
from punt_lux.display.connection.new_clients import NewClients
from punt_lux.display.connection.outbox_applier import OutboxApplier
from punt_lux.display.connection.screenshot_encoder import ScreenshotEncoder
from punt_lux.wire.model import PingMessage, PongMessage, ReadyMessage

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from punt_lux.display.connection.arrivals import Arrival
    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.display.connection.cross_host_leg import CrossHostLeg
    from punt_lux.display.connection.frame_handler import FrameHandler
    from punt_lux.display.connection.inbox import Inbox
    from punt_lux.display.connection.no_cross_host_leg import NoCrossHostLeg
    from punt_lux.display.connection.outbound import Interaction
    from punt_lux.display.connection.outbox import Outbox
    from punt_lux.display.connection.terminal_links import TerminalLinks
    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.wire.model import Message
    from punt_lux.wire.model.hub_id import HubId

logger = logging.getLogger(__name__)

__all__ = ["ConnectionLoop"]

_IDLE_SELECT_SECONDS = 1.0


@final
class ConnectionLoop:
    """Accepts every dial, reads and answers every client, flushes every writer.

    Runs on the connection thread alone and owns every client socket. One pass
    never blocks on a peer: sockets are non-blocking, replies go through each
    client's own buffer, and ``select`` is the only wait.
    """

    _new_clients: NewClients
    _handler: FrameHandler
    _inbox: Inbox
    _applier: OutboxApplier
    _waker: LoopWaker
    _terminal: TerminalLinks
    _screenshots: ScreenshotEncoder
    _introductions: MeshIntroductions
    _mint: GenerationMint
    _clock: Callable[[], float]
    _record_error: ErrorRecorder
    _by_generation: dict[ClientGeneration, ClientConnection]
    _is_stopping: bool
    __slots__ = (
        "_applier",
        "_by_generation",
        "_clock",
        "_handler",
        "_inbox",
        "_introductions",
        "_is_stopping",
        "_mint",
        "_new_clients",
        "_record_error",
        "_screenshots",
        "_terminal",
        "_waker",
    )

    def __new__(
        cls,
        *,
        listener: socket.socket,
        handler: FrameHandler,
        inbox: Inbox,
        outbox: Outbox,
        waker: LoopWaker,
        record_error: ErrorRecorder,
        cross_host: CrossHostLeg | NoCrossHostLeg,
        terminal: TerminalLinks,
        clock: Callable[[], float] = time.monotonic,
    ) -> Self:
        self = super().__new__(cls)
        listener.settimeout(0.0)
        self._handler = handler
        self._inbox = inbox
        self._screenshots = ScreenshotEncoder(outbox.post, record_error)
        self._introductions = MeshIntroductions(outbox)
        self._applier = OutboxApplier(
            outbox=outbox,
            inbox=inbox,
            send=self._reply_to,
            offer=self._offer_to,
            terminal=terminal,
            screenshots=self._screenshots,
        )
        self._terminal = terminal
        self._waker = waker
        self._new_clients = NewClients(listener, cross_host)
        self._mint = GenerationMint()
        self._clock = clock
        self._record_error = record_error
        self._by_generation = {}
        self._is_stopping = False
        return self

    def run(self) -> None:
        """Serve until ``Stop`` arrives, then close every client.

        Any exception a pass raises ends the loop and propagates: a Display that
        cannot serve its clients must exit and be restarted, not stall them.
        """
        try:
            while not self._is_stopping:
                self._pass()
        finally:
            self._terminal.close()
            self._screenshots.close()
            self._introductions.close()
            self._close_all()

    def _pass(self) -> None:
        connections = tuple(self._by_generation.values())
        by_fd = {c.socket.fileno(): c for c in connections}
        readable, writable = self._wait(connections)
        now = self._clock()
        self._waker.drain()
        if self._applier.apply(now):
            self._is_stopping = True
        for conn in self._ready(readable, by_fd):
            self._serve_reads(conn, now)
        for conn in self._ready(writable, by_fd):
            self._flush(conn, now)
        for conn in connections:
            self._flush(conn, now)  # also ends a writer stuck without a wake-up
        self._terminal.serve()
        self._report_sent()
        self._accept(readable, now)

    def _wait(
        self, connections: tuple[ClientConnection, ...]
    ) -> tuple[list[socket.socket], list[socket.socket]]:
        """Block until a socket is ready or a writer would be stuck.

        ``selectors`` rather than ``select.select``: the latter refuses
        descriptors of 1024 and above, which a busy Display can reach.
        """
        readable: list[socket.socket] = []
        writable: list[socket.socket] = []
        with selectors.DefaultSelector() as sel:
            self._register(sel, connections)
            timeout = self._select_timeout(
                connections,
                self._clock(),
                min(
                    self._new_clients.wait_seconds,
                    self._terminal.seconds_until_service(),
                ),
            )
            for key, events in sel.select(timeout):
                ready: socket.socket = key.data
                if events & selectors.EVENT_READ:
                    readable.append(ready)
                if events & selectors.EVENT_WRITE:
                    writable.append(ready)
        return readable, writable

    def _register(
        self, sel: selectors.BaseSelector, connections: tuple[ClientConnection, ...]
    ) -> None:
        """Watch the listener, the waker, every client and every terminal stream."""
        for sock in (self._new_clients.listener, self._waker.readable):
            sel.register(sock, selectors.EVENT_READ, sock)
        for conn in connections:
            events = selectors.EVENT_READ
            if conn.wants_write:
                events |= selectors.EVENT_WRITE
            sel.register(conn.socket, events, conn.socket)
        self._terminal.watch(sel)

    @staticmethod
    def _ready(
        sockets: list[socket.socket], by_fd: dict[int, ClientConnection]
    ) -> list[ClientConnection]:
        """Return the still-open connections behind ``sockets``.

        A socket closed earlier in the pass reports descriptor -1, and a
        descriptor the pass did not start with matches nothing, so a reused
        descriptor number can never reach the wrong connection.
        """
        return [c for s in sockets if (c := by_fd.get(s.fileno())) is not None]

    @staticmethod
    def _select_timeout(
        connections: tuple[ClientConnection, ...], now: float, cross_host_wait: float
    ) -> float:
        waits = [c.seconds_until_stuck(now) for c in connections if c.wants_write]
        return min([_IDLE_SELECT_SECONDS, cross_host_wait, *waits])

    def _accept(self, readable: list[socket.socket], now: float) -> None:
        """Admit each new client, from either leg, and greet it.

        No identity is recorded: that waits for the peer's own ``ConnectMessage``,
        so a client that has not identified bears no content.
        """
        for sock in self._new_clients.accept(readable):
            generation = self._mint.next()
            conn = ClientConnection(
                generation,
                sock,
                ClientWriter.serving(sock),
                is_hub=functools.partial(self._handler.is_hub, generation),
                record_error=self._record_error,
            )
            self._by_generation[conn.generation] = conn
            self._handler.admitted(generation, sock)
            self._send(conn, ReadyMessage(), now)

    def _serve_reads(self, conn: ClientConnection, now: float) -> None:
        if conn.generation not in self._by_generation:
            return  # ended earlier in this pass
        try:
            received = conn.receive(now)
        except ConnectionEndedError as exc:
            self._end(conn, str(exc))
            return
        for message in received.messages:
            if conn.generation not in self._by_generation:
                return
            self._serve_message(conn, message, now)
        if received.end is not None:
            self._end(conn, f"frame refused: {received.end}")

    def _serve_message(
        self, conn: ClientConnection, message: Message, now: float
    ) -> None:
        if isinstance(message, PingMessage):
            self._send(conn, PongMessage(ts=message.ts, display_ts=time.time()), now)
            return
        decision = self._handler.handle(conn.generation, message)
        for stale in decision.ends:
            self._end_generation(stale, "preempted by a newer connection")
        self._introductions.observe(conn, message, decision)
        self._post_all(decision.arrivals)
        for reply in decision.replies:
            self._send(conn, reply, now)
        if not decision.keep_open:
            self._end(conn, "the protocol ended the connection")
        self._release_to_terminal(conn, decision.terminal_of, now)

    def _release_to_terminal(
        self, conn: ClientConnection, hubs: tuple[HubId, ...], now: float
    ) -> None:
        """Stop reading ``conn`` as a client; its socket now carries a Hub's bytes."""
        for hub in hubs:
            self._flush(conn, now)
            if conn.generation not in self._by_generation:
                return
            if conn.wants_write:
                self._end(conn, "the terminal stream could not be accepted at once")
                return
            del self._by_generation[conn.generation]
            for arrival in self._handler.departed(conn.generation):
                self._inbox.post(arrival)
            self._terminal.offer(hub, conn.socket)

    def _post_all(self, arrivals: Iterable[Arrival]) -> None:
        for arrival in arrivals:
            self._inbox.post(arrival)

    def _reply_to(
        self, generation: ClientGeneration, message: Message, now: float
    ) -> None:
        if (conn := self._by_generation.get(generation)) is None:
            logger.debug("dropped a message for ended connection %s", generation)
            return
        self._send(conn, message, now)

    def _offer_to(
        self, item: Interaction, now: float
    ) -> tuple[InteractionOutcome, ...]:
        """Offer ``item`` to the client declaring its Hub; report what is known now.

        An accepted offer is reported ``sent`` once its bytes leave, and a client
        that ended on it reports every offer still buffered ``deferred``; neither
        is known here. An item naming no Hub is ``dropped``.
        """
        if item.hub_token is None:
            return (InteractionOutcome(item.key, "dropped"),)
        generation = self._handler.generation_for_hub(item.hub_token)
        conn = None if generation is None else self._by_generation.get(generation)
        if conn is None:
            return (InteractionOutcome(item.key, "deferred"),)
        try:
            is_accepted = conn.offer(item.key, item.event, now)
        except ConnectionEndedError as exc:
            self._end(conn, str(exc))
            return ()
        return () if is_accepted else (InteractionOutcome(item.key, "refused"),)

    def _report_sent(self) -> None:
        sent = tuple(o for c in self._by_generation.values() for o in c.outcomes())
        if sent:
            self._inbox.post(DeliveryReport(sent))

    def _send(self, conn: ClientConnection, message: Message, now: float) -> None:
        try:
            conn.send(message, now)
        except ConnectionEndedError as exc:
            self._end(conn, str(exc))

    def _flush(self, conn: ClientConnection, now: float) -> None:
        if conn.generation not in self._by_generation or not conn.wants_write:
            return
        try:
            conn.flush(now)
        except ConnectionEndedError as exc:
            self._end(conn, str(exc))

    def _end_generation(self, generation: ClientGeneration, reason: str) -> None:
        if (conn := self._by_generation.get(generation)) is not None:
            self._end(conn, reason)

    def _end(self, conn: ClientConnection, reason: str) -> None:
        if self._by_generation.pop(conn.generation, None) is None:
            return
        logger.info("client connection %s ended: %s", conn.generation, reason)
        self._introductions.departed(conn.generation)
        if unsent := conn.outcomes(is_closing=True):
            self._inbox.post(DeliveryReport(unsent))
        conn.close()
        self._post_all(self._handler.departed(conn.generation))

    def _close_all(self) -> None:
        for conn in tuple(self._by_generation.values()):
            self._by_generation.pop(conn.generation, None)
            conn.close()
        self._new_clients.shutdown()
