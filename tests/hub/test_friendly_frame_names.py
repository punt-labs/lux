"""The owner part of a frame name is the friendly name its owner declares."""

from __future__ import annotations

from typing import Self, final

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.client_listing import ClientListing
from punt_lux.operations.frame_owner_facts import FrameOwnerFacts
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.frame_ownership import FrameOwnership
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.scope import Scope


def _owned(*identities: tuple[str, ClientIdentity]) -> list[FrameOwnership]:
    """Return what the Hub tells the Display about a scene of each owner, in order."""
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store, clients = factory.display, factory.clients
    reader = FrameOwnerFacts(
        store, ClientListing(store, clients, Hub(), lambda _connection: 0)
    )
    owned: list[FrameOwnership] = []
    for connection, identity in identities:
        conn = ConnectionId(connection)
        factory.lifecycle.identify(conn, identity, UNOBSERVED)
        clients.named_sessions()
        scene_id = SceneId(f"{connection}-scene")
        store.replace_scene(
            Scope.in_process(conn), scene_id, [TextElement(id="t1", content="hi")]
        )
        owned.append(reader.facts_for(scene_id))
    return owned


def _info_rows(ownership: FrameOwnership) -> dict[str, str]:
    assert ownership.rows is not None
    return dict(ownership.rows)


class TestAFrameOwnedByADaemonWithAFriendlyName:
    def test_the_terminal_daemons_frame_is_named_terminals(self) -> None:
        (owned,) = _owned(("pty", ClientIdentity.terminal_daemon(30.0)))

        assert owned.scope_label == "Terminals"

    def test_the_info_panel_names_the_owner_the_same_way(self) -> None:
        (owned,) = _owned(("pty", ClientIdentity.terminal_daemon(30.0)))

        assert _info_rows(owned)["Client"] == "Terminals"

    def test_two_owners_with_one_friendly_name_are_numbered(self) -> None:
        first, second = _owned(
            ("a", ClientIdentity(kind="app", name="one", friendly="Terminals")),
            ("b", ClientIdentity(kind="app", name="two", friendly="Terminals")),
        )

        assert (first.scope_label, second.scope_label) == ("Terminals", "Terminals (2)")


class TestAFrameOwnedByAClientWithNoFriendlyName:
    def test_a_daemon_keeps_its_program_name(self) -> None:
        (owned,) = _owned(("v", ClientIdentity(kind="app", name="voxd")))

        assert owned.scope_label == "voxd"

    def test_a_checkout_keeps_its_project_name_whatever_it_declares(self) -> None:
        identity = ClientIdentity(
            kind="cli", name="lux-cli", repo="/w/lux", friendly="Command"
        )

        (owned,) = _owned(("c", identity))

        assert owned.scope_label == "lux"


class TestTheFriendlyNameIsOnlyShown:
    def test_the_connection_is_still_identified_by_its_own_name(self) -> None:
        (owned,) = _owned(("pty", ClientIdentity.terminal_daemon(30.0)))

        rows = _info_rows(owned)

        assert (rows["Declared name"], rows["Connection"]) == ("luxd-pty", "pty")


@final
class _Hub:
    """The Hub's store and lifecycle, recording which scenes it owes a resend."""

    _factory: HubStoreFactory
    _dirty: list[SceneId]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        self._dirty = []
        self._factory.lifecycle.present_as(self, lambda _connection: None)
        return self

    def mark_dirty(self, scene_id: SceneId) -> None:
        self._dirty.append(scene_id)

    def mark_menus(self) -> None:
        """Menus are not what these tests watch."""

    def declare(self, connection: str, identity: ClientIdentity) -> list[SceneId]:
        """Identify *connection* and return the scenes that owes a resend."""
        self._dirty.clear()
        self._factory.lifecycle.identify(ConnectionId(connection), identity, UNOBSERVED)
        return list(self._dirty)

    def show(self, connection: str, scene: str) -> None:
        self._factory.display.replace_scene(
            Scope.in_process(ConnectionId(connection)),
            SceneId(scene),
            [TextElement(id="t1", content="hi")],
        )

    def depart(self, connection: str) -> None:
        self._factory.lifecycle.depart(ConnectionId(connection))

    def names(self) -> dict[str, str]:
        """Return the name each connection's frames carry."""
        named = self._factory.clients.named_sessions()
        return {str(cid): named.name_of(cid, "?") for cid in named.sessions}


def _app(name: str, friendly: str | None = None) -> ClientIdentity:
    return ClientIdentity(kind="app", name=name, friendly=friendly)


def _applet(program: str, friendly: str | None = None) -> ClientIdentity:
    name = f"lux · lux · #1a · {program}"
    return ClientIdentity(kind="applet", name=name, friendly=friendly)


class TestARedeclaredFriendlyName:
    def test_the_owners_frames_take_it_and_are_resent(self) -> None:
        hub = _Hub()
        hub.declare("v", _app("voxd"))
        hub.show("v", "player")
        assert hub.names() == {"v": "voxd"}

        resent = hub.declare("v", _app("voxd", "Vox Player"))

        assert (hub.names(), len(resent)) == ({"v": "Vox Player"}, 1)

    def test_the_same_name_again_changes_nothing(self) -> None:
        hub = _Hub()
        hub.declare("a", _app("voxd", "Vox Player"))
        hub.declare("b", _app("other", "Vox Player"))
        hub.show("b", "player")
        before = hub.names()

        resent = hub.declare("b", _app("other", "Vox Player"))

        assert (hub.names(), resent) == (before, [])

    def test_other_holders_keep_their_numbers(self) -> None:
        hub = _Hub()
        hub.declare("a", _app("one", "Player"))
        hub.declare("b", _app("two", "Player"))
        hub.declare("c", _app("three", "Player"))
        hub.names()

        hub.declare("a", _app("one", "Radio"))

        assert hub.names() == {"a": "Radio", "b": "Player (2)", "c": "Player (3)"}


class TestAppletsThatShareOneName:
    def test_they_keep_the_first_ones_name_however_often_it_is_read(self) -> None:
        hub = _Hub()
        hub.declare("first", _applet("beads", "Beads"))
        hub.names()
        hub.declare("second", _applet("vox", "Vox"))

        reads = [hub.names(), hub.names()]

        assert reads == [{"first": "Beads", "second": "Beads"}] * 2

    def test_a_sibling_stays_shared_after_the_first_one_leaves(self) -> None:
        hub = _Hub()
        hub.declare("first", _applet("beads"))
        hub.declare("second", _applet("vox"))
        shared = hub.names()["second"]
        hub.depart("first")

        assert hub.names() == {"second": shared}
