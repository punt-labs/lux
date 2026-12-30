"""A direct link rides out a network that stops carrying traffic for a while.

A relay between the Hub and a TLS Display holds everything in both directions
without closing anything, as a lossy wireless network does. It sets no socket
timeout, so it never ends a connection the two ends kept.
"""

from __future__ import annotations

import logging
import selectors
import socket
import ssl
import threading
import time
from typing import TYPE_CHECKING, Protocol, Self, final

import pytest

from punt_lux.display.connection.arrivals import (
    ClientDeparted,
    ClientIdentified,
)
from punt_lux.display.connection.delivery_report import DeliveryReport
from punt_lux.display.connection.outbound import Interaction
from punt_lux.display.connection.peer_handler import PeerHandler
from punt_lux.display.display_log import DisplayLog
from punt_lux.display.pending_interactions import PendingInteractions
from punt_lux.hub.clients import ClientRegistry
from punt_lux.hub.cross_host_connector import CrossHostConnector
from punt_lux.hub.display_busy import DisplayBusyError
from punt_lux.hub.display_link import DisplayLink
from punt_lux.hub.frame_owner_facts import NoFrameOwnerFacts
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.liveness import DisplayLiveness
from punt_lux.hub.menu_registry import HubMenuRegistry
from punt_lux.hub.replicator import HubReplicator
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.kernel.connection_timing import CONNECTION_TIMING
from punt_lux.kernel.tls_residue import TLS_CALL
from punt_lux.trust import CertificateAuthority
from punt_lux.trust.tcp_liveness import TcpLiveness
from punt_lux.wire.model import PingMessage, PongMessage, ReadyMessage, SceneMessage
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.machine_name import MachineName
from punt_lux.wire.model.messages.remote_invocation import (
    RemoteEventHandlerInvocation,
)
from punt_lux.wire.model.scope import Scope
from tests.display._mtls_harness import LoopbackListener, MtlsMaterial
from tests.display.connection.connection_harness import ServedDisplay
from tests.wire.model.display_double import Peer, until
from tests.wire.model.test_cross_host_connector import _display_context, _hub_context

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from punt_lux.hub.hub_display import HubDisplay

pytestmark = pytest.mark.integration

# More than the loopback buffers hold, so a push during a pause blocks.
_LARGE = "x" * 8_000_000
_PAUSES = [
    3.0,
    pytest.param(6.0, marks=pytest.mark.slow),
    pytest.param(15.0, marks=pytest.mark.slow),
]
# An idle link rides out less than 6 s by luck of the keepalive's phase.
_IDLE_PAUSES = [
    pytest.param(6.0, marks=pytest.mark.slow),
    pytest.param(15.0, marks=pytest.mark.slow),
]


class _Far(Protocol):
    """Whatever the relay forwards to."""

    @property
    def port(self) -> int: ...
    def close(self) -> None: ...


@final
class _Relay:
    """Forwards TCP between the Hub and the Display, and can hold it all."""

    _listener: socket.socket
    _target: int
    _flowing: threading.Event
    _closing: threading.Event
    _thread: threading.Thread
    _accepted: int
    _dropping: threading.Event
    _dropped: threading.Event
    _rate: float  # bytes a second toward the Display; zero is unlimited
    ROOM: int = 0  # receive buffer for the Hub's end; zero leaves the system's

    def __new__(cls, target: int) -> Self:
        self = super().__new__(cls)
        self._listener = socket.create_server(("127.0.0.1", 0))
        if cls.ROOM:  # set before accepting, so the window is never shrunk
            self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, cls.ROOM)
        self._target = target
        self._flowing = threading.Event()
        self._flowing.set()
        self._closing = threading.Event()
        self._accepted = 0
        self._dropping = threading.Event()
        self._dropped = threading.Event()
        self._rate = 0.0
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()
        return self

    @property
    def port(self) -> int:
        return int(self._listener.getsockname()[1])

    @property
    def dials(self) -> int:
        return self._accepted

    def hold(self) -> None:
        self._flowing.clear()

    def release(self) -> None:
        self._flowing.set()

    def trickle(self, rate: float) -> None:
        """Carry what the Hub sends at ``rate`` bytes a second, never stopping."""
        self._rate = rate

    def drop_far_side(self) -> None:
        """Hold, and close the Display's end without telling the Hub's."""
        self.hold()
        self._dropping.set()
        assert self._dropped.wait(5.0)

    def close(self) -> None:
        self._closing.set()
        self._flowing.set()
        self._thread.join(5.0)
        self._listener.close()

    def _serve(self) -> None:
        pairs: dict[socket.socket, socket.socket] = {}
        orphans: list[socket.socket] = []  # Hub ends whose Display end is gone
        with selectors.DefaultSelector() as sel:
            sel.register(self._listener, selectors.EVENT_READ)
            while not self._closing.is_set():
                if self._dropping.is_set() and not self._dropped.is_set():
                    orphans = self._drop_far(sel, pairs)
                    self._dropped.set()
                if not self._flowing.wait(0.01):
                    continue
                while orphans:
                    orphans.pop().close()
                for key, _ in sel.select(0.01):
                    sock = key.fileobj
                    assert isinstance(sock, socket.socket)
                    if sock is self._listener:
                        self._open(sel, pairs)
                    elif sock in pairs and self._flowing.is_set():
                        self._forward(sel, pairs, sock)
            for sock in list(pairs):
                sock.close()

    def _drop_far(
        self, sel: selectors.BaseSelector, pairs: dict[socket.socket, socket.socket]
    ) -> list[socket.socket]:
        """Close every Display end; return the Hub ends left waiting."""
        near_ends = [s for s in pairs if s.getsockname()[1] == self.port]
        for near in near_ends:
            far = pairs.pop(near)
            del pairs[far]
            sel.unregister(near)
            sel.unregister(far)
            far.close()
        return near_ends

    def _open(
        self, sel: selectors.BaseSelector, pairs: dict[socket.socket, socket.socket]
    ) -> None:
        near = self._listener.accept()[0]
        far = socket.create_connection(("127.0.0.1", self._target))
        self._accepted += 1
        pairs[near], pairs[far] = far, near
        for sock in (near, far):
            sel.register(sock, selectors.EVENT_READ)

    def _forward(
        self,
        sel: selectors.BaseSelector,
        pairs: dict[socket.socket, socket.socket],
        sock: socket.socket,
    ) -> None:
        other = pairs[sock]
        try:
            if data := sock.recv(65536):
                other.sendall(data)
                if self._rate and sock.getsockname()[1] == self.port:
                    time.sleep(len(data) / self._rate)
                return
        except OSError:
            pass
        for end in (sock, other):
            sel.unregister(end)
            del pairs[end]
            end.close()


@final
class _Display:
    """A TLS Display that accepts every scene, answers pings and can click."""

    _listener: socket.socket
    _context: ssl.SSLContext
    _peers: list[Peer]
    _scenes: list[str]
    _clicks: list[str]
    _stop: threading.Event
    _thread: threading.Thread

    def __new__(cls, context: ssl.SSLContext) -> Self:
        self = super().__new__(cls)
        self._listener = socket.create_server(("127.0.0.1", 0))
        self._listener.settimeout(0.01)
        self._context = context
        self._peers = []
        self._scenes = []
        self._clicks = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()
        return self

    @property
    def port(self) -> int:
        return int(self._listener.getsockname()[1])

    @property
    def scenes(self) -> list[str]:
        return list(self._scenes)

    def click(self, element_id: str) -> None:
        """Ask the serving thread to send one click on the newest dial."""
        self._clicks.append(element_id)

    def close(self) -> None:
        self._stop.set()
        self._thread.join(5.0)
        for peer in self._peers:
            peer.close()
        self._listener.close()

    def _serve(self) -> None:
        while not self._stop.is_set():
            self._accept()
            for peer in list(self._peers):
                self._serve_peer(peer)

    # One thread serves every dial, so a dead dial's TLS error must not be left for the
    # next one to trip over: TLS_CALL clears it as the error passes through.
    def _accept(self) -> None:
        try:
            raw, _ = self._listener.accept()
            raw.settimeout(5.0)
            with TLS_CALL:
                peer = Peer(self._context.wrap_socket(raw, server_side=True))
                peer.send(ReadyMessage())
        except OSError:
            return
        self._peers.append(peer)

    def _serve_peer(self, peer: Peer) -> None:
        try:
            with TLS_CALL:
                self._answer(peer)
        except OSError:
            self._peers.remove(peer)

    def _answer(self, peer: Peer) -> None:
        while self._clicks and peer is self._peers[-1]:
            peer.send(
                RemoteEventHandlerInvocation(
                    element_id=self._clicks.pop(0), action="click"
                )
            )
        for seq, message in peer.read_numbered(1, timeout=0.005):
            if isinstance(message, SceneMessage):
                self._scenes.append(message.id)
            peer.accept(seq)
            if isinstance(message, PingMessage):
                peer.send(PongMessage(ts=message.ts))


@final
class _NoCallbackMenus:
    def callback_menu_wire(self) -> list[dict[str, object]]:
        return []


@final
class _Lifecycle:
    """A remote Display is never signalled from here."""

    def reap_unless(self, abandon: object, timeout: float = 2.0) -> bool:
        return False

    def ensure(self, timeout: float = 5.0) -> Path:
        msg = "the Hub never starts the Display"
        raise AssertionError(msg)


@final
class _Hub:
    """The real registry, link, replicator and keepalive, dialing through a relay."""

    _display: _Far
    _relay: _Relay
    _store: HubDisplay
    _registry: ClientRegistry
    _replicator: HubReplicator
    _liveness: DisplayLiveness
    _clicked: list[str]

    def __new__(
        cls, monkeypatch: pytest.MonkeyPatch, display: _Far, context: ssl.SSLContext
    ) -> Self:
        self = super().__new__(cls)
        self._display = display
        self._relay = _Relay(display.port)
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        self._store = factory.display
        monkeypatch.setattr("punt_lux.hub.clients.hub_display", self._store)
        self._clicked = []
        self._registry = ClientRegistry()
        link = DisplayLink(
            CrossHostConnector(
                host="localhost",
                port=self._relay.port,
                ssl_context=context,
                name="lux-mcp",
            )
        )
        link.events.set_fallback_handler(
            lambda message: self._clicked.append(message.element_id)
        )
        self._registry._client = link  # test seam
        self._replicator = HubReplicator(
            self._store.reader,
            HubMenuRegistry(factory.clients),
            _NoCallbackMenus(),
            self._registry,
            _Lifecycle(),
            self._store,
            NoFrameOwnerFacts(),
        )
        self._registry.attach_replicator(self._replicator)
        self._replicator.start()
        self._liveness = DisplayLiveness(self._registry)
        self._liveness.start()
        return self

    @property
    def relay(self) -> _Relay:
        return self._relay

    @property
    def display(self) -> _Display:
        assert isinstance(self._display, _Display)
        return self._display

    @property
    def registry(self) -> ClientRegistry:
        return self._registry

    @property
    def clicked(self) -> list[str]:
        return list(self._clicked)

    def show(self, name: str, content: str = "hello") -> None:
        self._store.replace_scene(
            Scope.in_process(ConnectionId("slow-network-caller")),
            SceneId(name),
            [TextElement(id=f"{name}-text", content=content)],
        )
        self._replicator.mark_dirty(SceneId(name))

    def warm_up(self) -> None:
        self.show("warm")
        assert until(lambda: "warm" in self.display.scenes, timeout=10.0)

    def stop_workers(self) -> None:
        """Stop as the Hub does: the keepalive, then the replicator."""
        self._liveness.stop()
        self._replicator.stop()

    def close(self) -> None:
        self._relay.release()
        self.stop_workers()
        self._relay.close()
        self._display.close()


@pytest.fixture
def hub(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[_Hub]:
    # A relayed loopback dial drops fast, which would look like a refused Hub.
    monkeypatch.setattr("punt_lux.hub.cross_host_connector._SOON_SECONDS", 0.0)
    authority = CertificateAuthority.create()
    display = _Display(_display_context(authority, tmp_path))
    wired = _Hub(monkeypatch, display, _hub_context(authority, tmp_path))
    yield wired
    wired.close()


@pytest.mark.parametrize("pause", _IDLE_PAUSES)
def test_an_idle_direct_link_survives_a_pause(hub: _Hub, pause: float) -> None:
    hub.warm_up()

    hub.relay.hold()
    time.sleep(pause)
    hub.relay.release()
    hub.show("after")

    assert until(lambda: "after" in hub.display.scenes, timeout=10.0)
    assert hub.relay.dials == 1


@pytest.mark.parametrize("content", ["hello", _LARGE], ids=["small", "large"])
@pytest.mark.parametrize("pause", _PAUSES)
def test_updates_and_clicks_waiting_arrive_once_after_a_pause(
    hub: _Hub, pause: float, content: str
) -> None:
    hub.warm_up()
    time.sleep(0.5)
    # The connect may deliver the warm scene twice; count only what follows.
    mark = len(hub.display.scenes)

    hub.relay.hold()
    hub.show("first", content)
    hub.display.click("ok-button")
    time.sleep(0.5)
    hub.show("second")
    time.sleep(pause - 0.5)
    hub.relay.release()

    assert until(lambda: "second" in hub.display.scenes, timeout=20.0)
    assert until(lambda: bool(hub.clicked), timeout=5.0)
    time.sleep(0.5)
    assert hub.display.scenes[mark:] == ["first", "second"]
    assert hub.clicked == ["ok-button"]
    assert hub.relay.dials == 1


@pytest.mark.slow
def test_a_query_behind_a_blocked_update_does_not_wait_out_the_pause(
    hub: _Hub,
) -> None:
    hub.warm_up()
    hub.relay.hold()
    hub.show("first", _LARGE)
    time.sleep(1.0)
    began = time.monotonic()

    with pytest.raises(DisplayBusyError):
        hub.registry.asks().query("get_display_info", timeout=1.0)

    assert time.monotonic() - began < 4.0
    hub.relay.release()
    assert until(lambda: "first" in hub.display.scenes, timeout=20.0)
    assert hub.relay.dials == 1


# Scaled down from a link that carries a large scene for minutes: the write takes
# longer than the patience, and what is left in the buffers far less than it.
_TRICKLE_PATIENCE = 3.0
_TRICKLE_BYTES_A_SECOND = 400_000
_TRICKLE_SCENE = "x" * 2_000_000


@pytest.mark.slow
def test_an_update_slower_to_send_than_the_patience_arrives_once(
    trickle_hub: _Hub,
) -> None:
    hub = trickle_hub
    hub.warm_up()
    time.sleep(0.5)
    mark = len(hub.display.scenes)
    hub.relay.trickle(_TRICKLE_BYTES_A_SECOND)

    hub.show("big", _TRICKLE_SCENE)

    assert until(lambda: "big" in hub.display.scenes, timeout=20.0)
    time.sleep(0.5)
    assert (hub.display.scenes[mark:], hub.relay.dials) == (["big"], 1)


@pytest.fixture
def trickle_hub(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[_Hub]:
    """A hub with a short patience and little room in flight."""
    apply = TcpLiveness.apply

    def small_send_buffer(liveness: TcpLiveness, sock: socket.socket) -> None:
        apply(liveness, sock)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 65536)

    monkeypatch.setattr(TcpLiveness, "apply", small_send_buffer)
    monkeypatch.setattr(_Relay, "ROOM", 65536)
    monkeypatch.setattr(
        "punt_lux.kernel.connection_timing._DIRECT_PATIENCE_SECONDS", _TRICKLE_PATIENCE
    )
    monkeypatch.setattr("punt_lux.hub.cross_host_connector._SOON_SECONDS", 0.0)
    authority = CertificateAuthority.create()
    display = _Display(_display_context(authority, tmp_path))
    wired = _Hub(monkeypatch, display, _hub_context(authority, tmp_path))
    yield wired
    wired.close()


@pytest.mark.slow
def test_a_hub_stop_during_a_blocked_update_stays_within_its_bounds(
    hub: _Hub,
) -> None:
    hub.warm_up()
    hub.relay.hold()
    hub.show("first", _LARGE)
    time.sleep(3.0)
    began = time.monotonic()

    hub.stop_workers()

    # The keepalive's join bound and the replicator's.
    assert time.monotonic() - began <= 8.5


@pytest.mark.slow
def test_a_display_that_answers_nothing_is_given_up_and_redialled(
    hub: _Hub, caplog: pytest.LogCaptureFixture
) -> None:
    hub.warm_up()
    caplog.set_level(logging.WARNING, logger="punt_lux.hub")

    hub.relay.hold()
    began = time.monotonic()

    assert until(lambda: "ended the direct link" in caplog.text, timeout=40.0)
    assert 30.0 <= time.monotonic() - began <= 36.0
    hub.relay.release()
    assert until(lambda: hub.relay.dials >= 2, timeout=10.0)
    assert caplog.text.count("ended the direct link") == 1


_HUB_HOST = "hub1.example.com"  # the name on the Hub's certificate


@final
class _Screen:
    """The render side of a real Display connection thread: it holds clicks."""

    _server: ServedDisplay[PeerHandler]
    _pending: PendingInteractions
    _token: str
    _departed: bool
    _refused: list[str]

    def __new__(cls, server: ServedDisplay[PeerHandler]) -> Self:
        self = super().__new__(cls)
        self._server = server
        self._pending = PendingInteractions()
        self._token = ""
        self._departed = False
        self._refused = []
        return self

    @property
    def has_hub(self) -> bool:
        return bool(self._token)

    @property
    def departed(self) -> bool:
        return self._departed

    @property
    def refused(self) -> list[str]:
        """Return the clicks given up on, each of which the Display undoes."""
        return list(self._refused)

    def click(self, element_id: str) -> None:
        event = RemoteEventHandlerInvocation(element_id=element_id, action="click")
        self._pending.admit([event], time.monotonic())

    def frame(self) -> None:
        """Do one frame's delivery work, as the render loop does."""
        now = time.monotonic()
        for arrival in self._server.thread.inbox.drain():
            if isinstance(arrival, ClientIdentified):
                self._token = arrival.hub.wire_token
            elif isinstance(arrival, ClientDeparted):
                self._departed = True
            elif isinstance(arrival, DeliveryReport):
                evicted = self._pending.apply_outcomes(arrival.outcomes, now)
                self._refused.extend(event.element_id for event in evicted.lost)
        evicted = self._pending.expire(now)
        self._refused.extend(event.element_id for event in evicted.lost)
        for held in self._pending.offerable(now):
            self._server.thread.outbox.post(
                Interaction(held.key, self._token, held.event)
            )
            self._pending.mark_in_flight([held.key])

    def run_until(self, condition: Callable[[], bool], timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.frame()
            if condition():
                return True
            time.sleep(0.01)
        return False


@final
class _Listening:
    """A Display's TLS listener, as the relay's far end."""

    _listener: LoopbackListener

    def __new__(cls, listener: LoopbackListener) -> Self:
        self = super().__new__(cls)
        self._listener = listener
        return self

    @property
    def port(self) -> int:
        return self._listener.port

    def close(self) -> None:
        """Leave the listener to the Display that serves it."""


@pytest.mark.slow
@pytest.mark.parametrize(
    "outage", [2.0, 9.0], ids=["back-within-the-hold", "back-after-it"]
)
def test_a_click_after_the_display_dropped_the_link_is_delivered_once_or_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outage: float
) -> None:
    monkeypatch.setattr(MachineName, "resolve", classmethod(lambda _: _HUB_HOST))
    ca = CertificateAuthority.create()
    material = MtlsMaterial(tmp_path, ca)
    server = ca.trust_anchor().build_ssl_context(purpose=ssl.Purpose.CLIENT_AUTH)
    server.load_cert_chain(*material.write_pair(*material.issue("localhost")))
    listener = LoopbackListener.serving(server)
    with ServedDisplay(
        PeerHandler.standard(DisplayLog()), cross_host=listener
    ) as display:
        context = _hub_context(ca, tmp_path)
        hub = _Hub(monkeypatch, _Listening(listener), context)
        screen = _Screen(display)
        try:
            assert screen.run_until(lambda: screen.has_hub, 10.0)

            hub.relay.drop_far_side()
            assert screen.run_until(lambda: screen.departed, 5.0)
            screen.click("ok-button")
            screen.run_until(lambda: False, outage)
            hub.relay.release()
            screen.run_until(lambda: bool(hub.clicked), 10.0)
            screen.run_until(lambda: False, 2.0)

            if outage < CONNECTION_TIMING.interaction_max_age:
                assert (hub.clicked, screen.refused) == (["ok-button"], [])
            else:
                assert (hub.clicked, screen.refused) == ([], ["ok-button"])
        finally:
            hub.close()
