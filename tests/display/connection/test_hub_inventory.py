"""Follow a private Hub's live roster through the real Display connection."""

from __future__ import annotations

import socket
import time
from cProfile import Profile
from unittest.mock import Mock

import pytest

from punt_lux.display import RenderLoop
from punt_lux.display.connection.arrivals import (
    CallbackMenusArrived,
    ClientDeparted,
    ClientIdentified,
    SceneArrived,
)
from punt_lux.display.connection.client_generation import ClientGeneration
from punt_lux.display.connection.peer_handler import PeerHandler
from punt_lux.display.display_log import DisplayLog
from punt_lux.display.replica.hub_inventory import HubInventory
from punt_lux.hub.callback_menu import CallbackMenuReplica
from punt_lux.hub.clients import ClientRegistry
from punt_lux.hub.connection_inventory import ConnectionInventory
from punt_lux.hub.display_link import DisplayLink
from punt_lux.hub.frame_owner_facts import NoFrameOwnerFacts
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.handshake_connector import HandshakeConnector
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.menu_registry import HubMenuRegistry
from punt_lux.hub.replicator import HubReplicator
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model import (
    CallbackMenuMessage,
    ConnectMessage,
    SceneMessage,
    TextElement,
)
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.frame_header import MAX_MESSAGE_SIZE
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.inventory_client import InventoryClient
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from tests.display.connection.connection_harness import ServedDisplay, wait_for
from tests.hub.test_room_placement import BLUE, GOLD
from tests.hub.test_room_snapshot import Resident


@pytest.mark.integration
def test_oversized_inventory_does_not_block_menus_or_next_scene() -> None:
    with (
        ServedDisplay(PeerHandler.standard(DisplayLog())) as server,
        DisplayLink.to_socket(
            server.path, name="private", kind="hub", auto_spawn=False
        ) as link,
    ):
        writer = link.desk.take_seat().current()
        menus = [{"label": "Projects", "items": []}]
        writer.set_callback_menus(CallbackMenuMessage([], inventory=()))
        huge = InventoryClient("cli", "", "", "", ("☃" * (MAX_MESSAGE_SIZE // 6),))
        writer.set_callback_menus(CallbackMenuMessage(menus, inventory=(huge,)))
        writer.send_scene(
            SceneMessage(
                id="next", frame_id="next", elements=[TextElement(id="t", content="ok")]
            )
        )
        arrivals = wait_for(server, 4)
        assert [a.menus for a in arrivals if isinstance(a, CallbackMenusArrived)] == [
            CallbackMenuMessage([], inventory=()),
            CallbackMenuMessage(menus),
        ]
        assert [a.scene.id for a in arrivals if isinstance(a, SceneArrived)] == ["next"]
        loop = RenderLoop(str(server.path))
        for arrival in arrivals:
            loop._intake.apply(arrival)
        assert not loop._addressing.inventories()[HubId.current()].available


def test_reidentification_retires_old_hub_and_label() -> None:
    loop = RenderLoop("unused.sock")
    handler = PeerHandler.standard(DisplayLog())
    generation = ClientGeneration(1)
    first, second = HubId("local.invalid", 1), HubId("local.invalid", 2)
    with socket.socket(socket.AF_UNIX) as sock:
        handler.admitted(generation, sock)
        for hub in (first, second):
            message = ConnectMessage(name="hub", kind="hub", hub_id=hub.wire_token)
            for arrival in handler.handle(generation, message).arrivals:
                loop._intake.apply(arrival)
            assert set(loop._addressing.inventories()) == {hub}
            assert not loop._addressing._book.hub_ambiguous()
        for arrival in handler.departed(generation):
            loop._intake.apply(arrival)
        assert not loop._addressing.inventories()


def test_inventory_reads_one_live_roster_for_all_contacts() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    for index in range(200):
        key = ConnectionId(f"client-{index}")
        store.lifecycle.arrive(key, UNOBSERVED)
        scope = Scope.in_process(key)
        if index % 2:
            scope = scope.from_terminal(TerminalOrigin("0a1b2c3d.1"))
        store.display.rooms.observe(scope)
    inventory = ConnectionInventory(store.clients, store.display)
    with Profile() as profile:
        rows = inventory.read()
    assert len(rows) == 200
    assert (
        sum(
            entry.callcount
            for entry in profile.getstats()
            if entry.code is type(store.clients).live_sessions.__code__
        )
        == 1
    )


def test_older_hub_is_live_but_has_no_inventory() -> None:
    loop = RenderLoop("unused.sock")
    hub = HubId("local.invalid", 1)
    generation = ClientGeneration(5)
    loop._intake.apply(ClientIdentified(generation, hub))
    assert not loop._addressing.inventories()[hub].available
    loop._intake.apply(ClientDeparted(generation, hub))
    assert loop._addressing.inventories() == {}


def test_empty_inventory_is_distinct_from_a_legacy_menu() -> None:
    legacy = {"type": "callback_menu", "submenus": []}
    assert CallbackMenuMessage.from_dict(legacy).to_dict() == legacy
    current = {**legacy, "inventory": []}
    assert CallbackMenuMessage.from_dict(current).to_dict() == current


def test_malformed_inventory_fails_at_decode() -> None:
    valid = InventoryClient("a", "Alice", "", "", ()).to_dict()
    for rows in (None, [valid, valid], [valid, {**valid, "scenes": [123]}]):
        with pytest.raises(ValueError, match="inventory"):
            CallbackMenuMessage.from_dict({"submenus": [], "inventory": rows})


def test_replaced_generation_cannot_restore_or_remove_inventory() -> None:
    loop = RenderLoop("unused.sock")
    apply = loop._intake.apply
    hub = HubId("local.invalid", 1)
    other = HubId("local.invalid", 2)
    old, new = ClientGeneration(4), ClientGeneration(7)
    clients = (InventoryClient("c", "name", "", "", ()),)
    stale = CallbackMenusArrived(hub, CallbackMenuMessage([], inventory=clients), old)
    apply(ClientIdentified(old, hub))
    apply(stale)
    assert loop._addressing.inventories()[hub].clients == clients
    apply(ClientIdentified(new, hub, transport="TLS"))
    apply(ClientIdentified(ClientGeneration(8), other))
    assert not loop._addressing.inventories()[hub].available
    apply(CallbackMenusArrived(hub, CallbackMenuMessage([], inventory=()), new))
    apply(stale)
    apply(ClientDeparted(old, hub, frozenset({hub, other})))
    assert loop._addressing.inventories() == {
        hub: HubInventory("TLS", True, ()),
        other: HubInventory(),
    }
    apply(ClientDeparted(new, hub))
    apply(stale)
    assert loop._addressing.inventories() == {other: HubInventory()}


def test_allowlisted_snapshot_tracks_placement_and_composed_scenes() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    inventory = ConnectionInventory(store.clients, store.display)
    alice = Resident(store, "Alice")
    alice.move(BLUE)
    key = alice.scope.connection_id
    scene = ConnectionScopedId.compose(key, "anchor")
    rows = inventory.read()
    assert rows == (InventoryClient(key, "Alice", "lux", BLUE, (scene,)),)
    message = CallbackMenuMessage([], inventory=rows)
    assert CallbackMenuMessage.from_dict(message.to_dict()) == message
    assert message.to_dict()["inventory"] == [
        {
            "key": key,
            "name": "Alice",
            "project": "lux",
            "room": BLUE,
            "scenes": [scene],
        }
    ]
    alice.move(GOLD)
    assert inventory.read()[0].room == GOLD


def test_anonymous_and_service_clients_expire_without_exposing_socket_paths() -> None:
    now = 0.0
    store = HubStoreFactory(GraceSetting(GracePeriod.default()), clock=lambda: now)
    inventory = ConnectionInventory(store.clients, store.display)
    store.lifecycle.arrive(ConnectionId("anon"), UNOBSERVED)
    service = ClientIdentity.terminal_daemon(30, "/private/terminal/socket")
    store.lifecycle.identify(service.connection_id, service, UNOBSERVED)
    anonymous, terminal = inventory.read()
    assert anonymous == InventoryClient("anon", "", "", "", ())
    assert terminal.name and "/private" not in str(terminal.to_dict())
    now = 31.0
    assert inventory.read() == (anonymous,)
    now = 1801.0
    assert inventory.read() == ()


@pytest.mark.integration
def test_private_hub_sends_joins_and_departures_without_frames() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    hub = HubId.current()
    with ServedDisplay(PeerHandler.standard(DisplayLog())) as server:
        loop = RenderLoop(str(server.path))
        registry = ClientRegistry()
        registry.use_remote(
            HandshakeConnector(
                name="private", kind="hub", socket_path=server.path, auto_spawn=False
            )
        )
        worker = HubReplicator(
            store.display.reader,
            HubMenuRegistry(store.clients),
            CallbackMenuReplica(store.clients),
            registry,
            Mock(),
            store.display,
            NoFrameOwnerFacts(),
        )
        worker.watch_inventory(ConnectionInventory(store.clients, store.display))
        registry.attach_replicator(worker)

        def expect(rows: tuple[InventoryClient, ...] | None) -> None:
            deadline = time.monotonic() + 4
            expected = {} if rows is None else {hub: HubInventory("Local", True, rows)}
            while time.monotonic() < deadline:
                for arrival in server.thread.inbox.drain():
                    loop._intake.apply(arrival)
                if loop._addressing.inventories() == expected:
                    return
                time.sleep(0.01)
            assert loop._addressing.inventories() == expected

        worker.start()
        try:
            registry.asks()
            expect(())
            identity = ClientIdentity(
                kind="cli", name="Reader", repo="/private/root/lux"
            )
            key = identity.connection_id
            store.lifecycle.identify(key, identity, UNOBSERVED)
            rows = (InventoryClient(key, "Reader", "lux", "", ()),)
            expect(rows)
            registry.drop(registry.asks().dial)
            expect(None)
            registry.asks()
            expect(rows)
            store.lifecycle.depart(key)
            expect(())
        finally:
            worker.stop()
            if registry.is_connected:
                registry.drop(registry.asks().dial)
