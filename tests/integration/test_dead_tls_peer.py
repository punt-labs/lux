"""One dead TLS connection leaves the other connections on its thread working."""

from __future__ import annotations

import asyncio
import contextlib
import queue
import selectors
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Self, final
from unittest.mock import MagicMock, patch

import pytest

from punt_lux.display.connection.arrivals import (
    ClientDeparted,
    ClientIdentified,
    SceneArrived,
)
from punt_lux.display.connection.link_arrivals import (
    HubTerminalArrival,
    TerminalDown,
    TerminalFrames,
    TerminalOffered,
    TerminalUp,
)
from punt_lux.display.connection.link_requests import (
    HubTerminalRequest,
    TerminalSend,
    TerminalWanted,
)
from punt_lux.display.connection.outbound import Interaction, Reply
from punt_lux.display.connection.peer_handler import PeerHandler
from punt_lux.display.display_log import DisplayLog
from punt_lux.hub.cross_host_link import CrossHostEndpoint
from punt_lux.hub.display_not_connected import DisplayNotConnectedError
from punt_lux.hub.handshake_connector import HandshakeConnector
from punt_lux.hub.ready_handshake import ReadyHandshake
from punt_lux.hub.terminal_tunnel import TerminalTunnel
from punt_lux.trust import CertificateAuthority
from punt_lux.wire.model import (
    PongMessage,
    ReadyMessage,
    SceneMessage,
    TextElement,
    send_message,
)
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.model.machine_name import MachineName
from punt_lux.wire.stream.frames import Frame, FrameKind
from tests.display._mtls_harness import LoopbackListener, MtlsMaterial
from tests.display.connection.connection_harness import ServedDisplay
from tests.kernel.test_tls_residue import TlsLinks

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterator

    from punt_lux.display.connection.arrivals import Arrival
    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.display.connection.frame_handler import FrameDecision
    from punt_lux.wire.model import Message

pytestmark = pytest.mark.integration


@pytest.fixture
def links(tmp_path: Path) -> Iterator[TlsLinks]:
    opened = TlsLinks(tmp_path)
    yield opened
    opened.close()


def test_a_failed_identity_send_leaves_the_other_links_waiting(
    links: TlsLinks,
) -> None:
    healthy, _ = links.pair()
    dialled, display = links.pair()
    dialled.settimeout(None)
    send_message(display, ReadyMessage())
    socket.socket.shutdown(dialled, socket.SHUT_WR)
    connector = HandshakeConnector(name="hub", kind="test")

    with pytest.raises(DisplayNotConnectedError):
        connector.complete_handshake(dialled, "display", 2.0)

    with pytest.raises(ssl.SSLWantReadError):
        healthy.recv(1)


def test_a_failed_ready_read_leaves_the_other_links_waiting(links: TlsLinks) -> None:
    healthy, _ = links.pair()
    dialled, _ = links.pair()
    dialled.settimeout(None)
    socket.socket.shutdown(dialled, socket.SHUT_RDWR)

    with pytest.raises(OSError):
        ReadyHandshake.receive(dialled, "display", 2.0)

    with pytest.raises(ssl.SSLWantReadError):
        healthy.recv(1)


_HOLD = "hold"
_HOST = "hub.example.com"
_WAIT_S = 10.0


@dataclass(frozen=True, slots=True)
class _HubFiles:
    """What a Hub process needs: where to dial and what to present."""

    port: int
    anchor: Path
    cert: Path
    key: Path
    daemon: Path


def _echo(daemon: Path) -> None:
    """Stand in for the terminal daemon: send back what each connection says."""
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(str(daemon))
    listener.listen()

    def serve(peer: socket.socket) -> None:
        with peer, contextlib.suppress(OSError):
            while data := peer.recv(65536):
                peer.sendall(data)

    while True:
        threading.Thread(
            target=serve, args=(listener.accept()[0],), daemon=True
        ).start()


def _run_hub(files: _HubFiles) -> None:
    """One Hub: its scene link and terminal tunnel, both redialled when lost.

    It runs until its standard input closes.
    """
    stop = threading.Event()

    def until_closed() -> None:
        sys.stdin.read()
        stop.set()

    threading.Thread(target=until_closed, daemon=True).start()
    context = ssl.create_default_context(cafile=str(files.anchor))
    context.load_cert_chain(str(files.cert), str(files.key))
    endpoint = CrossHostEndpoint("localhost", files.port, context)
    threading.Thread(target=_echo, args=(files.daemon,), daemon=True).start()
    while not files.daemon.exists():
        time.sleep(0.01)

    async def tunnel() -> None:
        async with TerminalTunnel(endpoint.terminal_dialer(), files.daemon).running():
            await asyncio.to_thread(stop.wait)

    threading.Thread(target=asyncio.run, args=(tunnel(),), daemon=True).start()
    link = endpoint.dial(name="lux-hub")
    seat = link.desk.take_seat()
    scene = SceneMessage(
        id="s", elements=[TextElement(id="t", content="x" * 2000)], frame_id="s"
    )
    while not stop.wait(0.05):
        with contextlib.suppress(OSError, RuntimeError, ValueError):
            if not link.is_connected:
                link.connect(listen=True)
            seat.current().send_scene(scene)
    link.close()


def run_named_hub(files: _HubFiles) -> None:
    """Run a Hub under a fixed machine name, so that no DNS answer decides it."""
    with patch.object(MachineName, "resolve", return_value=_HOST):
        _run_hub(files)


def _start_hub(files: _HubFiles) -> subprocess.Popen[bytes]:
    """Run one Hub in its own process, so that it has its own identity."""
    code = (
        "import sys; from pathlib import Path; "
        "from tests.integration import test_dead_tls_peer as t; "
        "t.run_named_hub(t._HubFiles(int(sys.argv[1]), *map(Path, sys.argv[2:])))"
    )
    paths = (files.anchor, files.cert, files.key, files.daemon)
    return subprocess.Popen(
        [sys.executable, "-c", code, str(files.port), *map(str, paths)],
        cwd=Path(__file__).parents[2],
        stdin=subprocess.PIPE,
    )


@final
class _Network:
    """A TCP forwarder between one Hub and the Display that can reset both ends."""

    _listener: socket.socket
    _target: int
    _cuts: queue.Queue[threading.Event]
    _closing: threading.Event
    _thread: threading.Thread

    def __new__(cls, target: int) -> Self:
        self = super().__new__(cls)
        self._listener = socket.create_server(("127.0.0.1", 0))
        self._target = target
        self._cuts = queue.Queue()
        self._closing = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()
        return self

    @property
    def port(self) -> int:
        return int(self._listener.getsockname()[1])

    def cut(self) -> None:
        """Reset every connection now; return once both ends have been told."""
        done = threading.Event()
        self._cuts.put(done)
        assert done.wait(_WAIT_S)

    def close(self) -> None:
        self._closing.set()
        self._thread.join(_WAIT_S)
        self._listener.close()

    def _serve(self) -> None:
        # One thread: a socket closed while another thread reads it sends no reset.
        with selectors.DefaultSelector() as sel:
            sel.register(self._listener, selectors.EVENT_READ)
            pairs: dict[socket.socket, socket.socket] = {}
            while not self._closing.is_set():
                if not self._cuts.empty():
                    self._reset(sel, pairs)
                    self._cuts.get().set()
                for key, _events in sel.select(0.01):
                    sock = key.fileobj
                    assert isinstance(sock, socket.socket)
                    if sock is self._listener:
                        self._open(sel, pairs)
                    elif sock in pairs:
                        self._forward(sel, pairs, sock)
            self._reset(sel, pairs)

    def _open(
        self,
        sel: selectors.BaseSelector,
        pairs: dict[socket.socket, socket.socket],
    ) -> None:
        near = self._listener.accept()[0]
        try:
            far = socket.create_connection(("127.0.0.1", self._target))
        except OSError:  # the Display has gone
            near.close()
            return
        pairs[near], pairs[far] = far, near
        for sock in (near, far):
            sel.register(sock, selectors.EVENT_READ)

    @staticmethod
    def _forward(
        sel: selectors.BaseSelector,
        pairs: dict[socket.socket, socket.socket],
        sock: socket.socket,
    ) -> None:
        other = pairs[sock]
        try:
            if data := sock.recv(65536):
                other.sendall(data)
                return
        except OSError:
            pass
        for end in (sock, other):
            sel.unregister(end)
            del pairs[end]
            end.close()

    @staticmethod
    def _reset(
        sel: selectors.BaseSelector, pairs: dict[socket.socket, socket.socket]
    ) -> None:
        for sock in list(pairs):
            sel.unregister(sock)
            linger = struct.pack("ii", 1, 0)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
            sock.close()
        pairs.clear()


@final
class _Holding:
    """The real handler, able to stall the connection thread between two passes."""

    _inner: PeerHandler
    _held: threading.Event
    _release: threading.Event

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._inner = PeerHandler.standard(DisplayLog())
        self._held = threading.Event()
        self._release = threading.Event()
        return self

    @contextlib.contextmanager
    def stalled(self, post: Callable[[Interaction], None]) -> Generator[None]:
        """Keep the thread inside one pass while the block runs."""
        self._held.clear()
        self._release.clear()
        post(Interaction(0, _HOLD, MagicMock()))
        assert self._held.wait(_WAIT_S)
        try:
            yield
        finally:
            self._release.set()

    def admitted(self, generation: ClientGeneration, sock: socket.socket) -> None:
        self._inner.admitted(generation, sock)

    def is_hub(self, generation: ClientGeneration) -> bool:
        return self._inner.is_hub(generation)

    def handle(self, generation: ClientGeneration, message: Message) -> FrameDecision:
        return self._inner.handle(generation, message)

    def departed(self, generation: ClientGeneration) -> tuple[Arrival, ...]:
        return self._inner.departed(generation)

    def generation_for_hub(self, hub_token: str) -> ClientGeneration | None:
        if hub_token == _HOLD:
            self._held.set()
            self._release.wait(_WAIT_S)
        return self._inner.generation_for_hub(hub_token)


@final
class _Watch:
    """What the render thread would see, kept in order."""

    _server: ServedDisplay[_Holding]
    _seen: list[Arrival]

    def __new__(cls, server: ServedDisplay[_Holding]) -> Self:
        self = super().__new__(cls)
        self._server = server
        self._seen = []
        return self

    @property
    def mark(self) -> int:
        return len(self._seen)

    def since(self, mark: int) -> list[Arrival]:
        self._seen.extend(self._server.thread.inbox.drain())
        return self._seen[mark:]

    def until(self, mark: int, found: Callable[[Arrival], bool], what: str) -> Arrival:
        deadline = time.monotonic() + _WAIT_S
        while time.monotonic() < deadline:
            for arrival in self.since(mark):
                if found(arrival):
                    return arrival
            time.sleep(0.005)
        raise AssertionError(f"never saw {what}: {self.since(mark)[-12:]}")

    def scene_link(self, mark: int, hub: HubId) -> ClientGeneration:
        arrival = self.until(
            mark,
            lambda a: isinstance(a, ClientIdentified) and a.hub == hub,
            f"the scene link of {hub}",
        )
        assert isinstance(arrival, ClientIdentified)
        return arrival.generation

    def terminal(self, mark: int, hub: HubId, kind: type) -> None:
        self.until(
            mark,
            lambda a: (
                isinstance(a, HubTerminalArrival)
                and a.hub == hub
                and isinstance(a.arrival, kind)
            ),
            f"{kind.__name__} from {hub}",
        )

    def round_trip(self, hub: HubId, data: bytes) -> None:
        """Prove both of ``hub``'s connections carry something sent after now."""
        mark = self.mark
        self.until(
            mark,
            lambda a: isinstance(a, SceneArrived) and a.hub == hub,
            f"a scene from {hub}",
        )
        frame = Frame(0, FrameKind.DATA, data)
        self._server.thread.outbox.post(HubTerminalRequest(hub, TerminalSend(frame)))
        self.until(
            mark,
            lambda a: (
                isinstance(a, HubTerminalArrival)
                and a.hub == hub
                and isinstance(a.arrival, TerminalFrames)
                and frame in a.arrival.frames
            ),
            f"the echo from {hub}",
        )


def test_cutting_one_hub_leaves_the_other_connected_and_it_returns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    short = Path(tempfile.mkdtemp(prefix="lux-"))
    monkeypatch.setenv("HOME", str(short))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(short))
    monkeypatch.setenv("LUX_SOCKET", str(short / "lux.sock"))

    ca = CertificateAuthority.create()
    material = MtlsMaterial(tmp_path, ca)
    server_context = ca.trust_anchor().build_ssl_context(
        purpose=ssl.Purpose.CLIENT_AUTH
    )
    server_context.load_cert_chain(*material.write_pair(*material.issue("localhost")))
    anchor = tmp_path / "anchor.pem"
    anchor.write_bytes(ca.trust_anchor().bundle_pem())
    listener = LoopbackListener.serving(server_context)

    networks = [_Network(listener.port) for _ in range(2)]
    hubs: list[_HubFiles] = []
    for index, network in enumerate(networks):
        cert, key = material.write_pair(*material.issue(_HOST))
        files = _HubFiles(network.port, anchor, cert, key, short / f"pty{index}.sock")
        hubs.append(files)
    handler = _Holding()
    processes: list[subprocess.Popen[bytes]] = []
    try:
        with ServedDisplay(handler, cross_host=listener) as server:
            processes.extend(_start_hub(files) for files in hubs)
            outbox = server.thread.outbox
            watch = _Watch(server)
            cut, kept = (HubId(_HOST, process.pid) for process in processes)
            scenes = {hub: watch.scene_link(0, hub) for hub in (cut, kept)}
            for link_id, hub in enumerate((cut, kept), start=1):
                watch.terminal(0, hub, TerminalOffered)
                outbox.post(HubTerminalRequest(hub, TerminalWanted(link_id)))
                watch.terminal(0, hub, TerminalUp)
                watch.round_trip(hub, b"before")
            started = watch.mark

            for attempt in range(3):
                mark = watch.mark
                with handler.stalled(outbox.post):
                    networks[0].cut()
                    # Writes waiting for the next pass, which makes them first.
                    outbox.post(Reply(scenes[cut], PongMessage(ts=0, display_ts=0)))
                    frame = Frame(0, FrameKind.DATA, b"in flight")
                    outbox.post(HubTerminalRequest(cut, TerminalSend(frame)))
                watch.terminal(mark, cut, TerminalDown)
                scenes[cut] = watch.scene_link(mark, cut)
                watch.terminal(mark, cut, TerminalUp)
                watch.round_trip(cut, b"recovered %d" % attempt)
                watch.round_trip(kept, b"unbroken %d" % attempt)

            lost = [
                arrival
                for arrival in watch.since(started)
                if (
                    isinstance(arrival, ClientDeparted)
                    and arrival.generation == scenes[kept]
                )
                or (
                    isinstance(arrival, HubTerminalArrival)
                    and arrival.hub == kept
                    and isinstance(arrival.arrival, TerminalDown)
                )
            ]
            assert lost == []
    finally:
        for process in processes:
            assert process.stdin is not None
            process.stdin.close()
            try:
                process.wait(5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        for network in networks:
            network.close()
        listener.shutdown()
        shutil.rmtree(short, ignore_errors=True)
