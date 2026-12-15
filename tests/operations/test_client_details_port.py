"""ClientDetailsPort — the Details command as the Hub's dispatch sees it.

The dispatch hands over a connection id and gets back an outcome that reports
itself. It cannot name an ``OpError``, so the port is where the operation's
typed result becomes one of the two outcomes.

The same class carries the wiring recipe both composition roots call, so a click
answers out of one store whichever root bound the renderer last.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, cast

from punt_lux.hub.client_lifecycle import ClientLifecycle
from punt_lux.hub.details_outcome import DetailsRefused, DetailsShown
from punt_lux.hub.details_renderer import ClientDetailsRenderer
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_clients import HubClientRegistry
from punt_lux.hub.hub_display import HubDisplay
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.inbox import inbox_depth_for
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.client_details_port import ClientDetailsPort
from punt_lux.operations.ports import HubPorts
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import SceneId

if TYPE_CHECKING:
    from punt_lux.operations.display_port import DisplayPort


class _Marks:
    """A DirtyMarker recording the scenes an install marked for the replicator."""

    _marked: list[str]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._marked = []
        return self

    def mark_dirty(self, scene_id: SceneId) -> None:
        self._marked.append(str(scene_id))

    def mark_menus(self) -> None:
        """The menu is not what a Details click changes."""

    @property
    def marked(self) -> list[str]:
        return self._marked


class _ForbiddenPort:
    """A DisplayPort that fails the test if the read reaches around to it."""

    def query(self, method: str, params: object) -> object:
        msg = f"Details reached around to the display: query({method!r})"
        raise AssertionError(msg)

    def ping(self, wait: float | None) -> object:
        msg = f"Details reached around to the display: ping({wait!r})"
        raise AssertionError(msg)


async def _no_event(_connection: ConnectionId, _timeout: float) -> None:
    return None


def _ports() -> HubPorts:
    """The collaborators a composition root hands the recipe, with no display."""
    return HubPorts(
        element_factory=hub_element_factory,
        ensure_writer=lambda _connection, _host: None,
        take_event=_no_event,
        inbox_depth=inbox_depth_for,
        display_port=cast("DisplayPort", _ForbiddenPort()),
    )


def _wired(
    store: HubDisplay, clients: HubClientRegistry, hub: Hub
) -> tuple[ClientDetailsPort, _Marks]:
    """Build the port the way a composition root does."""
    marks = _Marks()
    port = ClientDetailsPort.for_store(store, clients, marks, hub=hub, ports=_ports())
    return port, marks


def _named(
    lifecycle: ClientLifecycle, clients: HubClientRegistry, connection: str
) -> ConnectionId:
    """Record a client and take the read that names it, as the menu build does."""
    conn = ConnectionId(connection)
    identity = ClientIdentity(
        kind="applet", name="lux · lux · #4b97 · lux-beads", repo="/w/lux"
    )
    lifecycle.identify(conn, identity, UNOBSERVED)
    clients.named_sessions()
    return conn


class TestWhatTheDispatchGetsBack:
    """Shown, or nothing to show — and never an operations result type."""

    def test_a_live_client_is_shown(self) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        store = factory.display
        lifecycle = factory.lifecycle
        clients = factory.clients
        hub = Hub()
        port, _marks = _wired(store, clients, hub)

        assert port.render_details(_named(lifecycle, clients, "c1")) == DetailsShown()

    def test_a_client_the_hub_no_longer_holds_is_refused(self) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        store = factory.display
        clients = factory.clients
        hub = Hub()
        port, _marks = _wired(store, clients, hub)
        gone = ConnectionId("gone")

        assert port.render_details(gone) == DetailsRefused(gone)

    def test_a_refusal_installs_no_scene(self) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        clients = factory.clients
        store = factory.display
        hub = Hub()
        port, marks = _wired(store, clients, hub)

        port.render_details(ConnectionId("gone"))

        assert marks.marked == []
        assert list(store.live_scene_ids()) == []

    def test_the_port_satisfies_the_contract_the_dispatch_binds(self) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        store = factory.display
        clients = factory.clients
        hub = Hub()
        port, _marks = _wired(store, clients, hub)

        assert isinstance(port, ClientDetailsRenderer)


class TestHowACompositionRootBuildsIt:
    """One recipe, called by both roots — two doors onto one Hub."""

    def test_the_recipe_wires_a_working_command_over_the_store(self) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        store = factory.display
        lifecycle = factory.lifecycle
        clients = factory.clients
        hub = Hub()
        conn = _named(lifecycle, clients, "c1")
        port, marks = _wired(store, clients, hub)

        assert port.render_details(conn) == DetailsShown()
        composed = ConnectionScopedId.compose(conn, f"lux.client-details.{conn}")
        assert marks.marked == [composed]

    def test_either_root_shows_into_the_same_scene(self) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        lifecycle = factory.lifecycle
        clients = factory.clients
        store = factory.display
        hub = Hub()
        conn = _named(lifecycle, clients, "c1")
        mcp, _mcp_marks = _wired(store, clients, hub)
        rest, _rest_marks = _wired(store, clients, hub)

        assert mcp.render_details(conn) == DetailsShown()
        assert rest.render_details(conn) == DetailsShown()
        composed = ConnectionScopedId.compose(conn, f"lux.client-details.{conn}")
        assert list(store.live_scene_ids()) == [SceneId(composed)]
