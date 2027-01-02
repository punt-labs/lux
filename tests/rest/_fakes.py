"""Fakes and builders for the REST surface tests.

Each test drives the real Operations facade over fake collaborators — a fresh
HubDisplay, a recording replicator, a real Hub and registries, and a stub display
port — mounted on a bare FastAPI app through the real RestSurface. This exercises
the whole route → operation → result path without a display process, the same
fake-ports pattern the operations tests use.
"""

from __future__ import annotations

from collections.abc import Mapping

from fastapi import FastAPI
from fastapi.testclient import TestClient

from punt_lux.hub.callback_hold import CallbackRouter
from punt_lux.hub.callback_menu import CallbackMenuReplica
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.menu_registry import HubMenuRegistry
from punt_lux.kernel.client_host import UNOBSERVED, ClientHost
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.kernel.connection_identity import ConnectionSeed
from punt_lux.operations import HubPorts, Operations
from punt_lux.operations.display_reply import DisplayReply
from punt_lux.operations.operations_deps import OperationsDeps
from punt_lux.operations.room_requests import RoomAccess
from punt_lux.operations.session_inbox import SessionInbox
from punt_lux.rest import RestSurface
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.ids import SceneId

# The default identity every fake client declares, so its writes own scenes under
# a named ``cli`` caller; a test passes ``identity={}`` to send none and exercise
# the identity-less rejection (a 401 challenge on a write).
DEFAULT_IDENTITY = {
    "X-Lux-Client-Kind": "cli",
    "X-Lux-Client-Name": "rest-test",
    "X-Lux-Client-Host": "test-host",
    "X-Lux-Client-Repo": "/w/lux",
}

# The same declaration as a value, for standing the caller up as a listen leg: the
# leg and the identity are one registry write, so attaching needs both.
DEFAULT_IDENTITY_MODEL = ClientIdentity(
    kind="cli", name="rest-test", host="test-host", repo="/w/lux"
)

# The connection the default identity resolves to on every transport. A test that
# needs the caller push-reachable — registering a menu callback requires a live
# listen leg — registers a listener for this connection via ``listening=True``.
DEFAULT_CONNECTION = ConnectionSeed(
    {"kind": "cli", "name": "rest-test", "host": "test-host", "repo": "/w/lux"}
).connection_id


class SilentListener:
    """A CallbackListener whose wake does nothing — presence is what is tested."""

    def wake(self) -> None:
        """Stand in for a live leg's drain; these tests assert the gate."""


class Recorder:
    """A DirtyMarker that records the replicator signals an operation sends."""

    def __init__(self) -> None:
        self.dirtied: list[SceneId] = []
        self.menus = 0

    def mark_dirty(self, scene_id: SceneId) -> None:
        self.dirtied.append(scene_id)

    def mark_menus(self) -> None:
        self.menus += 1

    @property
    def disconnected_delay(self) -> float:
        return 0.0


class ForbiddenPort:
    """A DisplayPort that fails the test if any proxied call is made."""

    def query(self, method: str, params: Mapping[str, object]) -> DisplayReply:
        raise AssertionError(f"unexpected display proxy: query({method!r})")

    def ping(self, wait: float | None) -> DisplayReply:
        raise AssertionError(f"unexpected display proxy: ping({wait!r})")

    @property
    def is_connected(self) -> bool:
        return False


class ForbiddenInbox:
    """Inbox port helpers that fail the test if pub-sub *delivery* is reached.

    REST exposes no recv route, so ``bind_inbox`` must never fire through these
    fakes — wiring the process-singleton inbox here would smuggle global state
    into an otherwise-isolated fixture; failing loud surfaces an unexpected call
    instead (the ForbiddenPort philosophy). ``ensure_writer`` is a permitted
    no-op: ``menu_set`` arms the owner's inbox writer so a click has somewhere to
    land, and that arming is expected on the write path.
    """

    def ensure_writer(self, connection_id: ConnectionId, host: ClientHost) -> None:
        """A permitted no-op: menu_set arms the writer; no queue is stood up here."""
        del connection_id, host

    def bind_inbox(self, connection_id: ConnectionId) -> SessionInbox:
        raise AssertionError(f"unexpected pub-sub: bind_inbox({connection_id!r})")

    def inbox_depth(self, connection_id: ConnectionId) -> int:
        """Report no queued messages -- ``list_clients`` reads this, not pub-sub."""
        del connection_id
        return 0


class StubPort:
    """A DisplayPort returning one preset reply and recording the ping wait."""

    def __init__(self, reply: DisplayReply) -> None:
        self._reply = reply
        self.ping_wait: float | None = None

    def query(self, method: str, params: Mapping[str, object]) -> DisplayReply:
        return self._reply

    def ping(self, wait: float | None) -> DisplayReply:
        self.ping_wait = wait
        return self._reply

    @property
    def is_connected(self) -> bool:
        return True


def make_facade(
    *,
    display_port: object,
    factory: HubStoreFactory | None = None,
    router: CallbackRouter | None = None,
    rooms: RoomAccess | None = None,
) -> Operations:
    """Build the real facade over fresh domain objects and the given port.

    ``factory`` lets a caller hold the store (and its door) to inspect what an
    operation installed; a fresh one is made when it is not supplied. ``router`` lets a
    caller pre-register a listener so the callback routes see a push-reachable
    connection.
    """
    inbox = ForbiddenInbox()
    built = (
        factory
        if factory is not None
        else HubStoreFactory(GraceSetting(GracePeriod.default()))
    )
    clients = built.clients
    return Operations(
        OperationsDeps(
            built.display,
            Recorder(),
            lifecycle=built.lifecycle,
            clients=clients,
            hub=Hub(),
            menu_registry=HubMenuRegistry(clients),
            callback_router=router or CallbackRouter(clients),
            callback_menus=CallbackMenuReplica(clients),
            rooms=rooms if rooms is not None else "pre_cutover",
            ports=HubPorts(
                rooms=built.display.rooms,
                element_factory=hub_element_factory,
                ensure_writer=inbox.ensure_writer,
                bind_inbox=inbox.bind_inbox,
                inbox_depth=inbox.inbox_depth,
                display_port=display_port,  # type: ignore[arg-type]  # DisplayPort protocol; fakes satisfy it structurally
            ),
        ).concerns()
    )


def make_client(
    *,
    display_port: object | None = None,
    factory: HubStoreFactory | None = None,
    identity: Mapping[str, str] | None = None,
    listening: bool = False,
    rooms: RoomAccess | None = None,
) -> TestClient:
    """Mount the real REST surface over a fake-backed facade on a bare app.

    Pass ``factory`` to hold the store the routes install into. The client
    declares :data:`DEFAULT_IDENTITY` on every request unless ``identity`` overrides
    it; pass ``identity={}`` to send no identity headers (a write is then rejected).
    Pass ``listening=True`` to stand the caller up as a client that also holds a
    listen leg, which registering a menu callback requires.
    """
    port = display_port if display_port is not None else ForbiddenPort()
    app = FastAPI()
    built = (
        factory
        if factory is not None
        else HubStoreFactory(GraceSetting(GracePeriod.default()))
    )
    router = CallbackRouter(built.clients)
    if listening:
        built.lifecycle.attach(
            DEFAULT_CONNECTION, DEFAULT_IDENTITY_MODEL, SilentListener(), UNOBSERVED
        )
    facade = make_facade(display_port=port, factory=built, router=router, rooms=rooms)
    RestSurface(facade).mount(app)
    headers = dict(DEFAULT_IDENTITY if identity is None else identity)
    return TestClient(
        app,
        headers=headers,
        base_url="http://127.0.0.1:8430",
        client=("127.0.0.1", 4567),
    )
