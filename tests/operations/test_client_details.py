"""ClientDetailsOperations — the Hub's own answer to a Details click.

The Hub reports its record of one connection as a scene: the same record
``list_clients`` returns, narrowed to one client and rendered. What a menu label
stopped carrying — the declared name, the kind, the pid inside it — is here.

A click can outlive its client, so a connection the Hub no longer holds is a
refusal, never a blank frame.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, cast

from punt_lux.hub.client_lifecycle import ClientLifecycle
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_clients import HubClientRegistry
from punt_lux.hub.hub_display import HubDisplay
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.client_host import UNOBSERVED, ClientHost
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.client_details import ClientDetailsOperations
from punt_lux.operations.client_listing import ClientListing
from punt_lux.operations.scene_installer import SceneInstaller
from punt_lux.operations.scene_submission import SceneSubmission
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.element import Element as DomainElement
from punt_lux.wire.model.elements.table import TableElement
from punt_lux.wire.model.ids import SceneId, Topic
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.scene_results import SceneShown

if TYPE_CHECKING:
    import pytest

    from punt_lux.hub.named_sessions import NamedSession
    from punt_lux.operations.client_facts import ClientFacts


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


class _Clock:
    """A monotonic clock the test advances by hand, so a lease lapses on cue."""

    _now: float

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._now = 0.0
        return self

    def __call__(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


def _zero_inbox_depth(_connection_id: ConnectionId) -> int:
    """Report every connection's inbox empty; these tests don't exercise it."""
    return 0


def _wired(
    store: HubDisplay, clients: HubClientRegistry, hub: Hub
) -> tuple[ClientDetailsOperations, _Marks]:
    """Build the details operation over real stores, with no display in reach."""
    marks = _Marks()
    listing = ClientListing(store, clients, hub, _zero_inbox_depth)
    return ClientDetailsOperations(listing, SceneInstaller(store, marks)), marks


def _identity(name: str = "lux · lux · #4b97 · lux-notes") -> ClientIdentity:
    return ClientIdentity(kind="applet", name=name, repo="/Users/someone/lux")


def _named(
    lifecycle: ClientLifecycle,
    clients: HubClientRegistry,
    connection: str,
    identity: ClientIdentity,
) -> None:
    """Record a client and take the read that names it, as the menu build does."""
    lifecycle.identify(ConnectionId(connection), identity, UNOBSERVED)
    clients.named_sessions()


def _scoped(owner: str, scene_id: str) -> SceneId:
    """The store key ``scene_id`` composes to for a Details scene owned by ``owner``.

    A Details scene is written *for* the client it describes — the wire result
    still reports the caller's own raw name, but the store holds it composed
    against that same client's own connection (DES-086).
    """
    return SceneId(ConnectionScopedId.compose(ConnectionId(owner), scene_id))


def _rows(store: HubDisplay, owner: str, scene_id: str) -> dict[str, str]:
    """Read the field/value pairs out of the installed details table."""
    root = store.scene_roots(_scoped(owner, scene_id))[0]
    assert isinstance(root, TableElement)
    return {str(row[0]): str(row[1]) for row in root.rows}


def _details_title(identity: ClientIdentity) -> str | None:
    """Show one client's Details and return the title its frame was given."""
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    _named(factory.lifecycle, factory.clients, "c1", identity)
    details, _marks = _wired(factory.display, factory.clients, Hub())
    result = details.show_client_details(ConnectionId("c1"))
    assert isinstance(result, SceneShown)
    scene = _scoped("c1", result.scene_id)
    return factory.display.frames.presentation_for(scene).frame_title


class TestWhatDetailsReports:
    """The Hub's record of one connection, rendered."""

    def test_the_scene_carries_the_wire_identity_the_label_dropped(self) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        lifecycle = factory.lifecycle
        clients = factory.clients
        store = factory.display
        hub = Hub()
        _named(lifecycle, clients, "c1", _identity())
        details, _marks = _wired(store, clients, hub)

        result = details.show_client_details(ConnectionId("c1"))

        assert isinstance(result, SceneShown)
        rows = _rows(store, "c1", result.scene_id)
        assert rows["Client"] == "lux"  # what the menu calls it
        assert rows["Declared name"] == "lux · lux · #4b97 · lux-notes"
        assert rows["Kind"] == "applet"
        assert rows["Repository"] == "/Users/someone/lux"
        assert rows["Connection"] == "c1"

    def test_it_reports_the_host_the_hub_observed_and_its_own(self) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        lifecycle = factory.lifecycle
        clients = factory.clients
        store = factory.display
        hub = Hub()
        lifecycle.identify(ConnectionId("c1"), _identity(), ClientHost("127.0.0.1"))
        clients.named_sessions()
        details, _marks = _wired(store, clients, hub)

        result = details.show_client_details(ConnectionId("c1"))

        assert isinstance(result, SceneShown)
        rows = _rows(store, "c1", result.scene_id)
        assert rows["Client host"] == "127.0.0.1"
        assert rows["Hub host"] == hub.hostname

    def test_a_client_no_host_was_observed_for_reads_unknown_never_loopback(
        self,
    ) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        lifecycle = factory.lifecycle
        clients = factory.clients
        store = factory.display
        _named(lifecycle, clients, "c1", _identity())
        details, _marks = _wired(store, clients, Hub())

        result = details.show_client_details(ConnectionId("c1"))

        assert isinstance(result, SceneShown)
        assert _rows(store, "c1", result.scene_id)["Client host"] == "unknown"

    def test_a_client_seen_from_two_hosts_lists_both_in_first_seen_order(
        self,
    ) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        lifecycle = factory.lifecycle
        clients = factory.clients
        store = factory.display
        lifecycle.identify(ConnectionId("c1"), _identity(), ClientHost("10.0.0.5"))
        lifecycle.identify(ConnectionId("c1"), _identity(), ClientHost("127.0.0.1"))
        clients.named_sessions()
        details, _marks = _wired(store, clients, Hub())

        result = details.show_client_details(ConnectionId("c1"))

        assert isinstance(result, SceneShown)
        assert _rows(store, "c1", result.scene_id)["Client host"] == (
            "10.0.0.5, 127.0.0.1"
        )

    def test_it_reports_the_topics_and_scenes_the_client_holds(self) -> None:
        # "board" is installed through the real composition choke point
        # (SceneInstaller.install), so the store holds it under the composed
        # key "c1\x1fboard" — the Scenes row must still read the caller's own
        # raw name, never the composed key with its embedded separator.
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        lifecycle = factory.lifecycle
        clients = factory.clients
        store = factory.display
        hub = Hub()
        _named(lifecycle, clients, "c1", _identity())
        hub.register_writer(ConnectionId("c1"), lambda _msg: True)
        hub.subscribe(ConnectionId("c1"), Topic("work.saved"))
        group = hub_element_factory(ConnectionId("c1")).element_from_dict(
            {"kind": "text", "id": "t1", "content": "hi"}
        )
        installer = SceneInstaller(store, _Marks())
        installer.install(
            SceneSubmission.of(
                [cast("DomainElement", group)],
                "board",
                ScenePresentation(frame_id="f1"),
                None,
            ),
            owner=Scope.in_process(ConnectionId("c1")),
        )
        details, _marks = _wired(store, clients, hub)

        result = details.show_client_details(ConnectionId("c1"))

        assert isinstance(result, SceneShown)
        rows = _rows(store, "c1", result.scene_id)
        assert rows["Topics"] == "work.saved"
        assert rows["Scenes"] == "board"

    def test_an_empty_field_reads_as_none_rather_than_blank(self) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        lifecycle = factory.lifecycle
        clients = factory.clients
        store = factory.display
        hub = Hub()
        _named(lifecycle, clients, "c1", ClientIdentity(kind="app", name="voxd"))
        details, _marks = _wired(store, clients, hub)

        result = details.show_client_details(ConnectionId("c1"))

        assert isinstance(result, SceneShown)
        rows = _rows(store, "c1", result.scene_id)
        assert rows["Repository"] == "none"
        assert rows["Agent"] == "none"
        assert rows["Topics"] == "none"
        assert rows["Scenes"] == "none"

    def test_a_lease_that_never_lapses_reads_as_permanent(self) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        lifecycle = factory.lifecycle
        clients = factory.clients
        store = factory.display
        hub = Hub()
        _named(lifecycle, clients, "c1", ClientIdentity(kind="app", name="voxd"))
        details, _marks = _wired(store, clients, hub)

        result = details.show_client_details(ConnectionId("c1"))

        assert isinstance(result, SceneShown)
        assert _rows(store, "c1", result.scene_id)["Lease"] == "permanent"

    def test_a_declared_lease_reads_as_a_span_a_person_says(self) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        lifecycle = factory.lifecycle
        clients = factory.clients
        store = factory.display
        hub = Hub()
        _named(
            lifecycle,
            clients,
            "c1",
            ClientIdentity(
                kind="applet",
                name="lux · lux · #4b97 · notes",
                repo="/w/lux",
                lease_ttl=60.0,
            ),
        )
        details, _marks = _wired(store, clients, hub)

        result = details.show_client_details(ConnectionId("c1"))

        assert isinstance(result, SceneShown)
        assert _rows(store, "c1", result.scene_id)["Lease"] == "1m 00s"


class TestHowItIsShown:
    """Where the scene lands, and who owns it."""

    def test_the_scene_is_owned_by_the_client_it_describes(self) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        lifecycle = factory.lifecycle
        clients = factory.clients
        store = factory.display
        hub = Hub()
        _named(lifecycle, clients, "c1", _identity())
        details, _marks = _wired(store, clients, hub)

        result = details.show_client_details(ConnectionId("c1"))

        assert isinstance(result, SceneShown)
        owners = store.scene_owners(_scoped("c1", result.scene_id))
        assert [str(owner.connection_id) for owner in owners] == ["c1"]

    def test_the_frame_is_titled_with_the_program_it_runs(self) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        lifecycle = factory.lifecycle
        clients = factory.clients
        store = factory.display
        hub = Hub()
        _named(lifecycle, clients, "c1", _identity())
        details, _marks = _wired(store, clients, hub)

        result = details.show_client_details(ConnectionId("c1"))

        assert isinstance(result, SceneShown)
        presentation = store.frames.presentation_for(_scoped("c1", result.scene_id))
        assert presentation.frame_title == "lux-notes"  # the program; Display qualifies

    def test_a_client_named_on_its_own_account_is_titled_details(self) -> None:
        own = (
            ClientIdentity.terminal_daemon(60.0),
            ClientIdentity(kind="app", name="voxd"),
            ClientIdentity(kind="cli", name="lux-cli"),
        )
        assert [_details_title(identity) for identity in own] == ["Details"] * 3

    def test_a_client_with_a_repository_is_titled_with_its_program(self) -> None:
        identity = ClientIdentity(kind="cli", name="lux-cli", repo="/Users/someone/lux")

        assert _details_title(identity) == "lux-cli"

    def test_an_applet_with_no_repository_is_titled_with_its_program(self) -> None:
        identity = ClientIdentity(kind="applet", name="lux · lux · #4b97 · lux-notes")

        assert _details_title(identity) == "lux-notes"

    def test_an_anonymous_session_is_titled_with_its_name(self) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        clients = factory.clients
        factory.lifecycle.arrive(ConnectionId("c1"), UNOBSERVED)
        details, _marks = _wired(factory.display, clients, Hub())
        named = clients.named_sessions().named(ConnectionId("c1"), "client")

        result = details.show_client_details(ConnectionId("c1"))

        assert named is not None
        assert isinstance(result, SceneShown)
        scene = _scoped("c1", result.scene_id)
        assert factory.display.frames.presentation_for(scene).frame_title == named.name

    def test_two_clients_details_are_two_scenes(self) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        store = factory.display
        lifecycle = factory.lifecycle
        clients = factory.clients
        hub = Hub()
        _named(lifecycle, clients, "c1", _identity())
        _named(lifecycle, clients, "c2", ClientIdentity(kind="app", name="voxd"))
        details, _marks = _wired(store, clients, hub)

        first = details.show_client_details(ConnectionId("c1"))
        second = details.show_client_details(ConnectionId("c2"))

        assert isinstance(first, SceneShown)
        assert isinstance(second, SceneShown)
        assert first.scene_id != second.scene_id

    def test_asking_twice_repaints_the_same_scene(self) -> None:
        """A second look at one client replaces its frame instead of stacking one."""
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        store = factory.display
        lifecycle = factory.lifecycle
        clients = factory.clients
        hub = Hub()
        _named(lifecycle, clients, "c1", _identity())
        details, marks = _wired(store, clients, hub)

        first = details.show_client_details(ConnectionId("c1"))
        second = details.show_client_details(ConnectionId("c1"))

        assert isinstance(first, SceneShown)
        assert isinstance(second, SceneShown)
        assert first.scene_id == second.scene_id
        composed = str(_scoped("c1", first.scene_id))
        assert marks.marked == [composed, composed]

    def test_the_install_marks_the_scene_for_the_replicator(self) -> None:
        """The Hub writes its store and marks; the replicator does every send."""
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        store = factory.display
        lifecycle = factory.lifecycle
        clients = factory.clients
        hub = Hub()
        _named(lifecycle, clients, "c1", _identity())
        details, marks = _wired(store, clients, hub)

        result = details.show_client_details(ConnectionId("c1"))

        assert isinstance(result, SceneShown)
        assert marks.marked == [str(_scoped("c1", result.scene_id))]


class TestAClickThatOutlivedItsClient:
    """The menu is a replica; a lease can lapse between the paint and the pointer."""

    def test_a_connection_the_hub_no_longer_holds_is_refused(self) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        store = factory.display
        clients = factory.clients
        hub = Hub()
        details, _marks = _wired(store, clients, hub)

        result = details.show_client_details(ConnectionId("gone"))

        assert isinstance(result, OpError)
        assert result.code == "not_found"
        assert "gone" in result.reason

    def test_a_refusal_installs_no_scene(self) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        clients = factory.clients
        store = factory.display
        hub = Hub()
        details, marks = _wired(store, clients, hub)

        details.show_client_details(ConnectionId("gone"))

        assert marks.marked == []
        assert list(store.live_scene_ids()) == []

    def test_a_client_that_departed_after_the_paint_is_refused_and_not_recreated(
        self,
    ) -> None:
        """The entry is still on screen; the session behind it is gone.

        The refusal is the visible half. The other half is that the click leaves
        the Hub's roster exactly as the departure left it — a Details frame written
        for a departed connection would otherwise register it again and put a
        client back in ``list_clients`` that nothing is on the other end of.
        """
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        store = factory.display
        lifecycle = factory.lifecycle
        clients = factory.clients
        hub = Hub()
        _named(lifecycle, clients, "c1", _identity())
        lifecycle.depart(ConnectionId("c1"))
        details, marks = _wired(store, clients, hub)

        result = details.show_client_details(ConnectionId("c1"))

        assert isinstance(result, OpError)
        assert result.code == "not_found"
        assert dict(clients.live_sessions()) == {}
        assert marks.marked == []
        assert list(store.live_scene_ids()) == []

    def test_a_lease_that_lapses_by_the_read_is_refused_and_not_recreated(self) -> None:
        """The read that would name the client is the read that carries it off.

        The registry sweeps lapsed sessions as it is read, so the operation's own
        read can retire the client it was about to describe. One read is all it
        takes: presence and name come from the same instant, and there is no
        second read for the sweep to fall between.
        """
        clock = _Clock()
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()), clock=clock)
        lifecycle = factory.lifecycle
        store = factory.display
        clients = factory.clients
        hub = Hub()
        _named(
            lifecycle,
            clients,
            "c1",
            ClientIdentity(
                kind="applet",
                name="lux · lux · #4b97 · notes",
                repo="/w/lux",
                lease_ttl=60.0,
            ),
        )
        details, marks = _wired(store, clients, hub)

        clock.advance(61.0)  # the lease lapses while the entry sits on screen
        result = details.show_client_details(ConnectionId("c1"))

        assert isinstance(result, OpError)
        assert result.code == "not_found"
        assert dict(clients.live_sessions()) == {}
        assert marks.marked == []
        assert list(store.live_scene_ids()) == []


class TestDetailsAreNotTheOwnersContact:
    def test_installing_a_clients_details_does_not_renew_its_lease(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        clock = _Clock()
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()), clock)
        clients = factory.clients
        _named(factory.lifecycle, clients, "c1", _identity())
        details, _marks = _wired(factory.display, clients, Hub())
        read_facts = ClientListing.facts

        def lapse_after_the_read(
            listing: ClientListing, named: NamedSession
        ) -> ClientFacts:
            facts = read_facts(listing, named)
            clock.advance(1_000_000.0)  # the lease lapses between read and install
            return facts

        monkeypatch.setattr(ClientListing, "facts", lapse_after_the_read)

        result = details.show_client_details(ConnectionId("c1"))

        assert isinstance(result, SceneShown)
        assert ConnectionId("c1") not in clients.live_sessions()
