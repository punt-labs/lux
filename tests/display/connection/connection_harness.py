"""Doubles for driving the connection thread: a handler, a peer, a served socket."""

from __future__ import annotations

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
from punt_lux.display.connection.frame_handler import FrameDecision
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model import (
    ConnectMessage,
    HubManifestMessage,
    Message,
)
from punt_lux.wire.model.framing import recv_message, send_message
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.model.messages.wire_vocabulary import DISPLAY_VOCABULARY

if TYPE_CHECKING:
    from types import TracebackType

__all__ = [
    "BOOM_NAME",
    "HUB",
    "Peer",
    "RecordingHandler",
    "ServedDisplay",
    "wait_for",
]

HUB = HubId("pembroke", 7)
# A ConnectMessage with this name makes the handler raise a defect.
BOOM_NAME = "defect"
_CRASH_NAME = "crash"
_WAIT_SECONDS = 3.0


class RecordingHandler:
    """A FrameHandler that identifies on ``ConnectMessage`` and records threads."""

    _hubs: dict[str, ClientGeneration]
    _threads: set[int]
    _lock: threading.Lock
    __slots__ = ("_hubs", "_lock", "_threads")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._hubs = {}
        self._threads = set()
        self._lock = threading.Lock()
        return self

    @property
    def threads(self) -> frozenset[int]:
        """Thread idents that ran any handler method."""
        with self._lock:
            return frozenset(self._threads)

    def handle(self, generation: ClientGeneration, message: Message) -> FrameDecision:
        """Identify a Connect, forward a manifest, ignore the rest."""
        self._note_thread()
        if isinstance(message, ConnectMessage):
            if message.name == BOOM_NAME:
                msg = "handler defect"
                raise ProgrammerError(msg)
            if message.name == _CRASH_NAME:
                msg = "handler failure"
                raise RuntimeError(msg)
            self._hubs[message.hub_id] = generation
            return FrameDecision(arrivals=(ClientIdentified(generation, HUB),))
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
        return (ClientDeparted(generation, None),)

    def generation_for_hub(self, hub_token: str) -> ClientGeneration | None:
        """Return the client that connected declaring ``hub_token``."""
        self._note_thread()
        return self._hubs.get(hub_token)

    def _note_thread(self) -> None:
        with self._lock:
            self._threads.add(threading.get_ident())


class Peer:
    """A client dialling the Display's socket."""

    _sock: socket.socket
    __slots__ = ("_sock",)

    def __new__(cls, path: Path) -> Self:
        self = super().__new__(cls)
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.connect(str(path))
        return self

    @property
    def socket(self) -> socket.socket:
        """The peer's socket."""
        return self._sock

    def send(self, message: Message) -> None:
        """Send one framed message."""
        send_message(self._sock, message)

    def receive(self, timeout: float = _WAIT_SECONDS) -> Message | None:
        """Receive one message, or ``None`` after ``timeout`` seconds.

        Raises:
            ConnectionError: the Display closed the connection mid-message.
        """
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


class ServedDisplay:
    """A bound AF_UNIX listener served by a started ConnectionThread."""

    _dir: Path
    _listener: socket.socket
    _gate: WakeGate
    _handler: RecordingHandler
    _thread: ConnectionThread
    _peers: list[Peer]
    __slots__ = ("_dir", "_gate", "_handler", "_listener", "_peers", "_thread")

    def __new__(cls, handler: RecordingHandler) -> Self:
        self = super().__new__(cls)
        self._dir = Path(tempfile.mkdtemp(prefix="lux-"))
        self._listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._listener.bind(str(self._dir / "d.sock"))
        self._listener.listen(128)
        self._gate = WakeGate()
        self._handler = handler
        self._thread = ConnectionThread(
            listener=self._listener, handler=self._handler, wake=self._gate
        )
        self._peers = []
        return self

    @property
    def handler(self) -> RecordingHandler:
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


def wait_for(
    server: ServedDisplay, count: int, timeout: float = _WAIT_SECONDS
) -> list[Arrival]:
    """Drain the inbox until ``count`` arrivals have come or ``timeout`` passes."""
    got: list[Arrival] = []
    deadline = time.monotonic() + timeout
    while len(got) < count and time.monotonic() < deadline:
        got.extend(server.thread.inbox.drain())
        time.sleep(0.005)
    return got
