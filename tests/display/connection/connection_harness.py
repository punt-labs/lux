"""Doubles for driving the connection thread: a handler, a peer, a served socket."""

from __future__ import annotations

import fcntl
import shutil
import socket
import tempfile
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Self

from punt_lux.display.connection import ClientGeneration, WakeGate
from punt_lux.display.connection.arrivals import (
    Arrival,
    ClientDeparted,
    ClientIdentified,
    ManifestArrived,
)
from punt_lux.display.connection.connection_thread import ConnectionThread
from punt_lux.display.connection.cross_host_leg import CrossHostLeg
from punt_lux.display.connection.frame_handler import FrameDecision, FrameHandler
from punt_lux.display.connection.link_requests import HubTerminalRequest
from punt_lux.display.connection.terminal_link import TerminalLink
from punt_lux.display.connection.terminal_links import TerminalLinks
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model import (
    AcceptedMessage,
    ConnectMessage,
    HubManifestMessage,
    Message,
)
from punt_lux.wire.model.framing import recv_message, send_message
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.model.messages.wire_vocabulary import DISPLAY_VOCABULARY

if TYPE_CHECKING:
    from types import TracebackType

    from punt_lux.display.cross_host_pump import CrossHostPump
    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.display.handoff import Handoff

__all__ = [
    "BAD_DEPARTURE_NAME",
    "BOOM_NAME",
    "CRASH_NAME",
    "EXPLODING_HUB",
    "HUB",
    "Peer",
    "RecordingHandler",
    "ServedDisplay",
    "offer_daemon",
    "terminal_requests",
    "wait_for",
]

HUB = HubId("pembroke", 7)
# A ConnectMessage with this name makes the handler raise a defect.
BOOM_NAME = "defect"
CRASH_NAME = "crash"
TAKEOVER_NAME = "takeover"  # a Connect that preempts the client holding its hub_id
# A client that connects under this name makes ``departed`` raise for it.
BAD_DEPARTURE_NAME = "leaves-badly"
# Resolving this Hub token makes the handler raise.
EXPLODING_HUB = "explode"
_WAIT_SECONDS = 3.0


def offer_daemon(link: TerminalLink | TerminalLinks, path: Path) -> socket.socket:
    """Offer ``link`` a connection to a fixture daemon, as a Hub's tunnel would."""
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.connect(str(path))
    if isinstance(link, TerminalLinks):
        link.offer(HUB, sock)
    else:
        link.offer(sock)
    return sock


def terminal_requests(handoff: Handoff) -> tuple[object, ...]:
    """Drain the outbox, unwrapping the terminal requests, all of which name HUB."""
    posted: list[object] = []
    for item in handoff.outbox.drain():
        if isinstance(item, HubTerminalRequest):
            assert item.hub == HUB
            posted.append(item.request)
        else:
            posted.append(item)
    return tuple(posted)


def _ignore_errors(_severity: str, _message: str, _context: str) -> None:
    """Drop what the thread records."""


class RecordingHandler:
    """A FrameHandler that identifies on ``ConnectMessage`` and records threads."""

    _hubs: dict[str, ClientGeneration]
    _bad_departures: set[ClientGeneration]
    _threads: set[int]
    _lock: threading.Lock
    __slots__ = ("_bad_departures", "_hubs", "_lock", "_threads")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._hubs = {}
        self._bad_departures = set()
        self._threads = set()
        self._lock = threading.Lock()
        return self

    @property
    def threads(self) -> frozenset[int]:
        """Thread idents that ran any handler method."""
        with self._lock:
            return frozenset(self._threads)

    def admitted(self, generation: ClientGeneration, sock: socket.socket) -> None:
        """Note the thread; the recording handler keeps no sockets."""
        self._note_thread()

    def is_hub(self, generation: ClientGeneration) -> bool:
        """Whether ``generation`` declared a Hub."""
        return generation in self._hubs.values()

    def declare_hub(self, hub_token: str, generation: ClientGeneration) -> None:
        """Make ``generation`` the client that declared ``hub_token``."""
        self._hubs[hub_token] = generation

    def handle(self, generation: ClientGeneration, message: Message) -> FrameDecision:
        """Identify a Connect, forward a manifest, ignore the rest."""
        self._note_thread()
        if isinstance(message, ConnectMessage):
            if message.name == BOOM_NAME:
                msg = "handler defect"
                raise ProgrammerError(msg)
            if message.name == CRASH_NAME:
                msg = "handler failure"
                raise RuntimeError(msg)
            if message.name == BAD_DEPARTURE_NAME:
                self._bad_departures.add(generation)
            previous = self._hubs.get(message.hub_id)
            self._hubs[message.hub_id] = generation
            is_taking_over = message.name == TAKEOVER_NAME
            ends = (previous,) if is_taking_over and previous is not None else ()
            return FrameDecision(
                ends=ends, arrivals=(ClientIdentified(generation, HUB),)
            )
        if isinstance(message, HubManifestMessage):
            return FrameDecision(
                arrivals=(
                    ManifestArrived(
                        HUB, frozenset(message.scene_ids), frozenset({HUB})
                    ),
                )
            )
        return FrameDecision()

    def departed(self, generation: ClientGeneration) -> tuple[Arrival, ...]:
        """Report the departure."""
        self._note_thread()
        if generation in self._bad_departures:
            msg = "departure failure"
            raise RuntimeError(msg)
        return (ClientDeparted(generation, None),)

    def generation_for_hub(self, hub_token: str) -> ClientGeneration | None:
        """Return the client that connected declaring ``hub_token``."""
        self._note_thread()
        if hub_token == EXPLODING_HUB:
            msg = "hub lookup failure"
            raise RuntimeError(msg)
        return self._hubs.get(hub_token)

    def _note_thread(self) -> None:
        with self._lock:
            self._threads.add(threading.get_ident())


class Peer:
    """A client dialling the Display's socket."""

    _sock: socket.socket
    _seq: int
    __slots__ = ("_seq", "_sock")

    def __new__(cls, path: Path) -> Self:
        self = super().__new__(cls)
        self._seq = 0
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.connect(str(path))
        return self

    @property
    def socket(self) -> socket.socket:
        """The peer's socket."""
        return self._sock

    def send(self, message: Message) -> None:
        """Send one framed message, numbered as the Hub's dial writer does."""
        self._seq += 1
        send_message(self._sock, message, self._seq)

    def receive(self, timeout: float = _WAIT_SECONDS) -> Message | None:
        """Receive one message that is not an acceptance, or ``None`` on timeout.

        Raises:
            ConnectionError: the Display closed the connection mid-message.
        """
        while (message := self.receive_any(timeout)) is not None:
            if not isinstance(message, AcceptedMessage):
                return message
        return None

    def receive_any(self, timeout: float = _WAIT_SECONDS) -> Message | None:
        """Receive one message of any kind, or ``None`` after ``timeout`` seconds."""
        return recv_message(self._sock, DISPLAY_VOCABULARY, timeout)

    def is_closed_by_display(self, timeout: float = _WAIT_SECONDS) -> bool:
        """Whether the Display closes this connection within ``timeout``."""
        self._sock.settimeout(timeout)
        try:
            while data := self._sock.recv(65536):
                del data
        except TimeoutError:
            return False
        except OSError:
            return True
        return True

    def close(self) -> None:
        """Close the peer's socket."""
        self._sock.close()


class ServedDisplay[H: FrameHandler]:
    """A bound AF_UNIX listener served by a started ConnectionThread."""

    _dir: Path
    _listener: socket.socket
    _gate: WakeGate
    _handler: H
    _thread: ConnectionThread
    _peers: list[Peer]
    __slots__ = ("_dir", "_gate", "_handler", "_listener", "_peers", "_thread")

    def __new__(
        cls,
        handler: H,
        *,
        min_listener_fd: int = 0,
        record_error: ErrorRecorder = _ignore_errors,
        cross_host: CrossHostPump | None = None,  # PY-TS-14 OK: the leg is opt-in
    ) -> Self:
        """Bind a listener; ``min_listener_fd`` moves it to at least that descriptor.

        ``record_error`` receives what the connection thread records; it ignores
        it by default.
        """
        self = super().__new__(cls)
        self._dir = Path(tempfile.mkdtemp(prefix="lux-"))
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(str(self._dir / "d.sock"))
        listener.listen(128)
        if min_listener_fd:
            moved = fcntl.fcntl(listener.fileno(), fcntl.F_DUPFD, min_listener_fd)
            listener.close()
            listener = socket.socket(fileno=moved)
        self._listener = listener
        self._gate = WakeGate()
        self._handler = handler
        self._thread = ConnectionThread(
            listener=self._listener,
            handler=self._handler,
            wake=self._gate,
            record_error=record_error,
            cross_host=None if cross_host is None else CrossHostLeg(cross_host),
        )
        self._peers = []
        return self

    @property
    def handler(self) -> H:
        """The handler the thread consults."""
        return self._handler

    @property
    def thread(self) -> ConnectionThread:
        """The connection thread under test."""
        return self._thread

    @property
    def gate(self) -> WakeGate:
        """The wake gate the render side would open."""
        return self._gate

    @property
    def listener(self) -> socket.socket:
        """The bound listening socket."""
        return self._listener

    @property
    def path(self) -> Path:
        """The socket path."""
        return self._dir / "d.sock"

    def dial(self) -> Peer:
        """Connect a new peer; it is closed when the display is."""
        peer = Peer(self.path)
        self._peers.append(peer)
        return peer

    def __enter__(self) -> Self:
        self._thread.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._thread.stop()
        for peer in self._peers:
            peer.close()
        self._listener.close()
        shutil.rmtree(self._dir, ignore_errors=True)


def wait_for[H: FrameHandler](
    server: ServedDisplay[H], count: int, timeout: float = _WAIT_SECONDS
) -> list[Arrival]:
    """Drain the inbox until ``count`` arrivals have come or ``timeout`` passes."""
    got: list[Arrival] = []
    deadline = time.monotonic() + timeout
    while len(got) < count and time.monotonic() < deadline:
        got.extend(server.thread.inbox.drain())
        time.sleep(0.005)
    return got
