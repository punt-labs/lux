"""The owner part of a frame name is the friendly name its owner declares."""

from __future__ import annotations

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
