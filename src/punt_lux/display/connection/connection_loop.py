"""ConnectionLoop -- the select loop that serves every client socket."""

from __future__ import annotations

import logging
import select
import socket
import time
from typing import TYPE_CHECKING, Self, assert_never, final

from punt_lux.display.connection.client_connection import (
    ClientConnection,
    ConnectionEndedError,
)
from punt_lux.display.connection.client_generation import GenerationMint
from punt_lux.display.connection.client_writer import ClientWriter
from punt_lux.display.connection.loop_waker import LoopWaker
from punt_lux.display.connection.outbound import Interaction, Reply, Stop
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model import PingMessage, PongMessage, ReadyMessage

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.display.connection.frame_handler import FrameHandler
    from punt_lux.display.connection.inbox import Inbox
    from punt_lux.display.connection.outbox import Outbox
    from punt_lux.wire.model import Message

logger = logging.getLogger(__name__)

__all__ = ["ConnectionLoop"]

_IDLE_SELECT_SECONDS = 1.0
_PASS_FAILURE_PAUSE_SECONDS = 0.05


@final
class ConnectionLoop:
    """Accepts every dial, reads and answers every client, flushes every writer.

    Runs on the connection thread alone and owns every client socket. One pass
    never blocks on a peer: sockets are non-blocking, replies go through each
    client's own buffer, and ``select`` is the only wait.
    """

    _listener: socket.socket
    _handler: FrameHandler
    _inbox: Inbox
    _outbox: Outbox
    _waker: LoopWaker
    _mint: GenerationMint
    _clock: Callable[[], float]
    _by_generation: dict[ClientGeneration, ClientConnection]
    _is_stopping: bool
    __slots__ = (
        "_by_generation",
        "_clock",
        "_handler",
        "_inbox",
        "_is_stopping",
        "_listener",
        "_mint",
        "_outbox",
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
        clock: Callable[[], float] = time.monotonic,
    ) -> Self:
        self = super().__new__(cls)
        listener.settimeout(0.0)
        self._listener = listener
        self._handler = handler
        self._inbox = inbox
        self._outbox = outbox
        self._waker = waker
        self._mint = GenerationMint()
        self._clock = clock
        self._by_generation = {}
        self._is_stopping = False
        return self

    def run(self) -> None:
        """Serve until ``Stop`` arrives, then close every client.

        A pass that raises anything but a defect is logged and the loop goes on;
        a defect (``ProgrammerError``) ends the loop and propagates.
        """
        try:
            while not self._is_stopping:
                try:
                    self._pass()
                except ProgrammerError:
                    raise
                except Exception:  # crash boundary: one bad pass must not end serving
                    logger.exception("a connection pass failed; carrying on")
                    time.sleep(_PASS_FAILURE_PAUSE_SECONDS)
        finally:
            self._close_all()

    def _pass(self) -> None:
        connections = tuple(self._by_generation.values())
        by_fd = {c.socket.fileno(): c for c in connections}
        readable, writable = self._wait(connections)
        now = self._clock()
        self._waker.drain()
        self._apply_outbound(now)
        for conn in self._ready(readable, by_fd):
            self._serve_reads(conn, now)
        for conn in self._ready(writable, by_fd):
            self._flush(conn, now)
        for conn in connections:
            self._flush(conn, now)  # also ends a writer stuck without a wake-up
        if self._listener in readable:
            self._accept(now)

    def _wait(
        self, connections: tuple[ClientConnection, ...]
    ) -> tuple[list[socket.socket], list[socket.socket]]:
        """Block in ``select`` until a socket is ready or a writer would be stuck."""
        readable, writable, _ = select.select(
            [self._listener, self._waker.readable, *(c.socket for c in connections)],
            [c.socket for c in connections if c.wants_write],
            [],
            self._select_timeout(connections, self._clock()),
        )
        return readable, writable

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
    def _select_timeout(connections: tuple[ClientConnection, ...], now: float) -> float:
        waits = [c.seconds_until_stuck(now) for c in connections if c.wants_write]
        return min([_IDLE_SELECT_SECONDS, *waits])

    def _accept(self, now: float) -> None:
        while True:
            try:
                sock, _ = self._listener.accept()
            except (BlockingIOError, InterruptedError):
                return
            except OSError:
                logger.exception("accept failed")
                return
            conn = ClientConnection(self._mint.next(), sock, ClientWriter())
            self._by_generation[conn.generation] = conn
            self._send(conn, ReadyMessage(), now)

    def _serve_reads(self, conn: ClientConnection, now: float) -> None:
        if conn.generation not in self._by_generation:
            return  # ended earlier in this pass
        try:
            messages = conn.receive()
        except ConnectionEndedError as exc:
            self._end(conn, str(exc))
            return
        for message in messages:
            if conn.generation not in self._by_generation:
                return
            self._serve_message(conn, message, now)

    def _serve_message(
        self, conn: ClientConnection, message: Message, now: float
    ) -> None:
        if isinstance(message, PingMessage):
            self._send(conn, PongMessage(ts=message.ts, display_ts=time.time()), now)
            return
        try:
            decision = self._handler.handle(conn.generation, message)
        except ProgrammerError:
            raise
        except Exception:  # handler boundary: a request left unanswered ends the dial
            logger.exception("handling %s failed", type(message).__name__)
            self._end(conn, "the handler failed")
            return
        for arrival in decision.arrivals:
            self._inbox.post(arrival)
        for reply in decision.replies:
            self._send(conn, reply, now)
        if not decision.keep_open:
            self._end(conn, "the protocol ended the connection")

    def _apply_outbound(self, now: float) -> None:
        for item in self._outbox.drain():
            match item:
                case Reply(generation=generation, message=message):
                    self._reply_to(generation, message, now)
                case Interaction(hub_token=token, event=event):
                    self._deliver(token, event, now)
                case Stop():
                    self._is_stopping = True
                case _:
                    assert_never(item)

    def _reply_to(
        self, generation: ClientGeneration, message: Message, now: float
    ) -> None:
        if (conn := self._by_generation.get(generation)) is None:
            logger.debug("dropped a reply for ended connection %s", generation)
            return
        self._send(conn, message, now)

    def _deliver(self, token: str | None, event: Message, now: float) -> None:
        generation = None if token is None else self._handler.generation_for_hub(token)
        if generation is None:
            logger.debug("no live client for an interaction's Hub; dropped")
            return
        self._reply_to(generation, event, now)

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

    def _end(self, conn: ClientConnection, reason: str) -> None:
        if self._by_generation.pop(conn.generation, None) is None:
            return
        logger.info("client connection %s ended: %s", conn.generation, reason)
        conn.close()
        for arrival in self._handler.departed(conn.generation):
            self._inbox.post(arrival)

    def _close_all(self) -> None:
        for conn in tuple(self._by_generation.values()):
            self._by_generation.pop(conn.generation, None)
            conn.close()
