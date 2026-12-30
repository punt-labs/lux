"""A Display that serves every dial but stops reading, over a real socket.

The real replicator, registry, link and handshake against a Display listening on a
private Unix socket. The write deadline is shortened so each verdict takes a fraction
of a second.
"""

from __future__ import annotations

import itertools
import os
import socket
import tempfile
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Self, final

import pytest

from punt_lux.hub.clients import ClientRegistry
from punt_lux.hub.cross_host_connector import CrossHostConnector
from punt_lux.hub.display_link import DisplayLink
from punt_lux.hub.frame_owner_facts import NoFrameOwnerFacts
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.late_display_grace import LATE_VERDICT_LIMIT
from punt_lux.hub.liveness import DisplayLiveness
from punt_lux.hub.menu_registry import HubMenuRegistry
from punt_lux.hub.replicator import HubReplicator
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.trust import CertificateAuthority
from punt_lux.wire.model import PingMessage, PongMessage, ReadyMessage, SceneMessage
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.scope import Scope
from tests.wire.model.display_double import Peer, until
from tests.wire.model.test_cross_host_connector import _display_context, _hub_context

if TYPE_CHECKING:
    import ssl
    from collections.abc import Callable, Iterator

    from punt_lux.hub.hub_display import HubDisplay

pytestmark = pytest.mark.integration

_SCENE = SceneId("s1")
# Far more than a Unix socket buffers, so a push to a Display not reading stalls.
_LARGE = "x" * 2_000_000
_WRITE_DEADLINE = 0.2


@final
class _BusyDisplay:
    """Serves every dial's handshake; reads nothing until ``recover`` is called."""

    _listener: socket.socket
    _peers: list[Peer]
    _reading: threading.Event
    _stop: threading.Event
    _thread: threading.Thread
    _scenes: list[str]

    def __new__(cls, path: Path) -> Self:
        self = super().__new__(cls)
        self._listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._listener.bind(str(path))
        self._listener.listen(64)
        self._listener.settimeout(0.01)
        self._peers = []
        self._reading = threading.Event()
        self._stop = threading.Event()
        self._scenes = []
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()
        return self

    @property
    def dials(self) -> int:
        """Return how many dials have been served."""
        return len(self._peers)

    @property
    def scenes(self) -> list[str]:
        """Return the scenes read whole, in order."""
        return list(self._scenes)

    def recover(self) -> None:
        """Start reading and accepting on every dial."""
        self._reading.set()

    def freeze(self) -> None:
        """Stop reading again."""
        self._reading.clear()

    def close(self) -> None:
        """Stop serving and hang up."""
        self._stop.set()
        self._thread.join(2.0)
        for peer in self._peers:
            peer.close()
        self._listener.close()

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._listener.accept()
            except TimeoutError:
                pass
            else:
                peer = Peer(conn)
                peer.send(ReadyMessage())
                self._peers.append(peer)
            if self._reading.is_set():
                self._drain()

    def _drain(self) -> None:
        for peer in self._peers:
            try:
                for seq, message in peer.read_numbered(1, timeout=0.01):
                    peer.accept(seq)
                    if isinstance(message, SceneMessage):
                        self._scenes.append(message.id)
            except OSError:
                continue  # a dial the Hub already gave up


@final
class _Lifecycle:
    """Records when the Hub killed the Display; there is no process to signal."""

    _reaped_at: list[float]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._reaped_at = []
        return self

    @property
    def reaped_at(self) -> list[float]:
        """Return the monotonic time of each kill."""
        return list(self._reaped_at)

    def reap_unless(self, abandon: Callable[[int], bool], timeout: float = 2.0) -> bool:
        if abandon(os.getpid()):  # the Display double listens in this process
            return False
        self._reaped_at.append(time.monotonic())
        return True

    def ensure(self, timeout: float = 5.0) -> Path:
        msg = "the Hub never starts the Display"
        raise AssertionError(msg)


@final
class _NoCallbackMenus:
    """A CallbackMenuReader with no registered session callbacks."""

    def callback_menu_wire(self) -> list[dict[str, object]]:
        return []


@pytest.fixture
def socket_path() -> Path:
    # A short path: tmp_path is too long for a Unix socket on macOS.
    return Path(tempfile.mkdtemp(prefix="lux-")) / "d.sock"


@pytest.fixture
def display(socket_path: Path) -> Iterator[_BusyDisplay]:
    busy = _BusyDisplay(socket_path)
    yield busy
    busy.close()


@pytest.fixture
def lifecycle() -> _Lifecycle:
    return _Lifecycle()


@pytest.fixture
def factory() -> HubStoreFactory:
    return HubStoreFactory(GraceSetting(GracePeriod.default()))


@pytest.fixture
def store(factory: HubStoreFactory) -> HubDisplay:
    return factory.display


@pytest.fixture
def registry(socket_path: Path) -> ClientRegistry:
    clients = ClientRegistry()
    clients._client = DisplayLink.to_socket(  # test seam
        socket_path, name="lux-mcp", kind="hub", auto_spawn=False
    )
    return clients


@pytest.fixture
def replicator(
    factory: HubStoreFactory,
    store: HubDisplay,
    display: _BusyDisplay,
    registry: ClientRegistry,
    lifecycle: _Lifecycle,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[HubReplicator]:
    monkeypatch.setattr(
        "punt_lux.hub.socket_line.SCENE_WRITE_DEADLINE_SECONDS", _WRITE_DEADLINE
    )
    monkeypatch.setattr("punt_lux.hub.clients.hub_display", store)
    repl = HubReplicator(
        store.reader,
        HubMenuRegistry(factory.clients),
        _NoCallbackMenus(),
        registry,
        lifecycle,
        store,
        NoFrameOwnerFacts(),
    )
    registry.attach_replicator(repl)
    repl.start()
    yield repl
    repl.stop()


def _show(store: HubDisplay, replicator: HubReplicator, content: str) -> None:
    """Show content as the one scene; empty content leaves only the menu."""
    if not content:
        replicator.mark_menus()
        return
    store.replace_scene(
        Scope.in_process(ConnectionId("slow-display-caller")),
        _SCENE,
        [TextElement(id="t1", content=content)],
    )
    replicator.mark_dirty(_SCENE)


@pytest.fixture
def keepalive(replicator: HubReplicator, registry: ClientRegistry) -> Iterator[None]:
    live = DisplayLiveness(registry, interval=0.1, ping_timeout=0.1)
    live.start()
    yield
    live.stop()


@pytest.mark.parametrize(
    "content", ["hello", _LARGE, ""], ids=["small", "large", "none"]
)
def test_a_display_that_never_reads_is_stopped_once_the_grace_has_passed(
    store: HubDisplay,
    replicator: HubReplicator,
    lifecycle: _Lifecycle,
    keepalive: None,
    content: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    grace = 2.0
    monkeypatch.setattr("punt_lux.hub.late_display_grace.LATE_GRACE_SECONDS", grace)
    caplog.set_level("WARNING", logger="punt_lux.hub.late_display_grace")
    began = time.monotonic()

    _show(store, replicator, content)

    assert until(lambda: bool(lifecycle.reaped_at), timeout=8.0)
    assert lifecycle.reaped_at[0] - began >= grace
    assert until(lambda: "accepted no frame" in caplog.text, timeout=1.0)


@pytest.mark.parametrize("content", ["hello", _LARGE], ids=["small", "large"])
def test_a_display_busy_inside_the_grace_gets_its_content_back(
    store: HubDisplay,
    replicator: HubReplicator,
    display: _BusyDisplay,
    lifecycle: _Lifecycle,
    keepalive: None,
    content: str,
) -> None:
    _show(store, replicator, content)
    # Well past the verdict limit: the count alone is spent, and every stall the
    # keepalive finds has had the chance to be charged against the scene.
    assert until(lambda: display.dials > 3 * LATE_VERDICT_LIMIT, timeout=20.0)
    assert lifecycle.reaped_at == []

    display.recover()

    assert until(lambda: _SCENE in display.scenes, timeout=10.0)
    assert not store.is_quarantined(_SCENE)
    assert lifecycle.reaped_at == []


@pytest.mark.parametrize("content", ["hello", ""], ids=["small", "menus-only"])
def test_a_recovery_ends_the_run_so_a_later_stall_is_judged_afresh(
    store: HubDisplay,
    replicator: HubReplicator,
    display: _BusyDisplay,
    lifecycle: _Lifecycle,
    keepalive: None,
    content: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    grace = 4.0
    monkeypatch.setattr("punt_lux.hub.late_display_grace.LATE_GRACE_SECONDS", grace)
    _show(store, replicator, content)
    assert until(lambda: display.dials > LATE_VERDICT_LIMIT, timeout=3.0)
    display.recover()
    time.sleep(grace + 1.0)  # past the first run's time bound, and reading

    display.freeze()
    froze = time.monotonic()

    assert until(lambda: bool(lifecycle.reaped_at), timeout=12.0)
    assert lifecycle.reaped_at[0] - froze >= grace


_THREE = ("s1", "s2", "s3")


@final
class _RemoteDisplay:
    """A Display on another host, over TLS, that one scene hangs or crashes.

    Reading the poison scene, a hanging one stops reading for good and a crashing
    one ends every dial.
    """

    _listener: socket.socket
    _context: ssl.SSLContext
    _poison: str
    _crashes: bool
    _peers: list[Peer]
    _served: int
    _is_hung: bool
    _stop: threading.Event
    _thread: threading.Thread

    def __new__(cls, context: ssl.SSLContext, poison: str, *, crashes: bool) -> Self:
        self = super().__new__(cls)
        self._listener = socket.create_server(("127.0.0.1", 0), backlog=64)
        self._listener.settimeout(0.01)
        self._context = context
        self._poison = poison
        self._crashes = crashes
        self._peers = []
        self._served = 0
        self._is_hung = False
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()
        return self

    @property
    def port(self) -> int:
        """Return the port it listens on."""
        return int(self._listener.getsockname()[1])

    @property
    def dials(self) -> int:
        """Return how many dials have been served."""
        return self._served

    def close(self) -> None:
        """Stop serving and hang up."""
        self._stop.set()
        self._thread.join(3.0)
        self._hang_up()
        self._listener.close()

    def _serve(self) -> None:
        while not self._stop.is_set():
            self._accept()
            if not self._is_hung:
                self._drain()

    def _accept(self) -> None:
        try:
            raw, _ = self._listener.accept()
            raw.settimeout(2.0)
            peer = Peer(self._context.wrap_socket(raw, server_side=True))
            peer.send(ReadyMessage())
        except OSError:
            return
        self._peers.append(peer)
        self._served += 1

    def _drain(self) -> None:
        for peer in list(reversed(self._peers)):
            try:
                for seq, message in peer.read_numbered(1, timeout=0.005):
                    if isinstance(message, SceneMessage) and message.id == self._poison:
                        self._fail()
                        return
                    peer.accept(seq)
                    if isinstance(message, PingMessage):
                        peer.send(PongMessage(ts=message.ts))
            except OSError:
                self._peers.remove(peer)

    def _fail(self) -> None:
        if self._crashes:
            self._hang_up()
        else:
            self._is_hung = True

    def _hang_up(self) -> None:
        for peer in self._peers:
            peer.close()
        self._peers = []


@pytest.fixture
def remote(
    request: pytest.FixtureRequest,
    tmp_path: Path,
    registry: ClientRegistry,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[_RemoteDisplay]:
    """A remote Display, dialed by the registry instead of the local socket."""
    # The shortened keepalive would otherwise look like a Display refusing the Hub.
    monkeypatch.setattr("punt_lux.hub.cross_host_connector._SOON_SECONDS", 0.0)
    # Still longer than the write deadline, so the link is judged as a direct one.
    monkeypatch.setattr(
        "punt_lux.kernel.connection_timing._DIRECT_PATIENCE_SECONDS", 0.5
    )
    poison, crashes = request.param
    authority = CertificateAuthority.create()
    served = _RemoteDisplay(
        _display_context(authority, tmp_path), poison, crashes=crashes
    )
    registry._client = DisplayLink(  # test seam
        CrossHostConnector(
            host="localhost",
            port=served.port,
            ssl_context=_hub_context(authority, tmp_path),
            name="lux-mcp",
        )
    )
    yield served
    served.close()


def _show_all(
    store: HubDisplay, replicator: HubReplicator, order: tuple[str, ...]
) -> None:
    for name in order:
        store.replace_scene(
            Scope.in_process(ConnectionId("slow-display-caller")),
            SceneId(name),
            [TextElement(id="t1", content="hello")],
        )
        replicator.mark_dirty(SceneId(name))


def _quarantined(store: HubDisplay) -> list[str]:
    return [name for name in _THREE if store.is_quarantined(SceneId(name))]


@pytest.mark.parametrize(
    ("remote", "order"),
    [
        ((poison, False), order)
        for poison in _THREE
        for order in itertools.permutations(_THREE)
    ],
    indirect=["remote"],
    ids=[
        f"hang-{poison}-sent-{''.join(o[1] for o in order)}"
        for poison in _THREE
        for order in itertools.permutations(_THREE)
    ],
)
def test_a_remote_display_that_hangs_costs_no_scene_its_place(
    store: HubDisplay,
    remote: _RemoteDisplay,  # before the replicator, which takes the link's writer
    replicator: HubReplicator,
    registry: ClientRegistry,
    lifecycle: _Lifecycle,
    order: tuple[str, ...],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    grace = 0.5
    monkeypatch.setattr("punt_lux.hub.late_display_grace.LATE_GRACE_SECONDS", grace)
    live = DisplayLiveness(registry, interval=0.1, ping_timeout=0.1)
    live.start()
    began = time.monotonic()
    try:
        _show_all(store, replicator, order)
        # Long enough for the verdict limit to be spent twice over.
        assert until(
            lambda: (
                remote.dials > 2 * LATE_VERDICT_LIMIT
                and time.monotonic() - began > 6 * grace
            ),
            timeout=30.0,
        )
    finally:
        live.stop()

    assert _quarantined(store) == []
    assert lifecycle.reaped_at == []


@pytest.mark.parametrize(
    "remote", [(name, True) for name in _THREE], indirect=True, ids=_THREE
)
def test_a_remote_display_that_a_scene_crashes_has_that_scene_quarantined(
    store: HubDisplay,
    remote: _RemoteDisplay,  # before the replicator, which takes the link's writer
    replicator: HubReplicator,
    registry: ClientRegistry,
    request: pytest.FixtureRequest,
) -> None:
    poison = request.node.callspec.id
    live = DisplayLiveness(registry, interval=0.1, ping_timeout=0.5)
    live.start()
    try:
        _show_all(store, replicator, _THREE)

        assert until(lambda: poison in _quarantined(store), timeout=20.0)
        time.sleep(1.0)
    finally:
        live.stop()

    assert _quarantined(store) == [poison]
