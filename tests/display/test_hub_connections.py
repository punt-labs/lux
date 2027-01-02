"""The Help browser presents the Display's layout and the live Hub inventory."""

from __future__ import annotations

from unittest.mock import Mock

from punt_lux.display.hub_connections import HubConnections
from punt_lux.display.replica.address_rendering import AddressRendering
from punt_lux.display.replica.hub_inventory import HubInventory, InventoryClient
from punt_lux.display.tiling.tile_action import MoveToRoom, TileAction
from punt_lux.wire.model.hub_id import HubId
from tests.display.test_frame_origin_rooms import _HUB, _Desk


def _client(name: str, room: str = "", *scenes: str) -> InventoryClient:
    return InventoryClient(key=name, name=name, project="lux", room=room, scenes=scenes)


def _inventory(*clients: InventoryClient) -> HubInventory:
    return HubInventory(available=True, transport="TLS", clients=clients)


def test_unknown_placement_is_never_the_visible_room() -> None:
    desk = _Desk()
    layout = desk.tiles._layout
    first = layout.rooms.current
    first.rename("Build")
    second = layout.rooms.room(2)
    second.rename("Review")
    desk.send("report", room=first.id)
    desk.go(2)
    addresses = Mock(spec=AddressRendering)
    addresses.inventories.return_value = {
        _HUB: _inventory(
            _client("Terminal", "", "s-term"),
            _client("Writer", second.id, "s-report"),
            _client("No window"),
            _client("Listener", second.id),
        )
    }
    source = HubConnections(addresses, desk.scenes, desk.tiles)
    before = layout.selected
    (hub,) = source.read()
    assert (hub.clients, hub.frames, hub.transport) == (4, 2, "TLS")
    assert [(room.name, room.frames) for room in hub.rooms] == [
        ("Build", 2),
        ("Review", 0),
        ("None", 0),
    ]
    build, review, unplaced = hub.rooms
    assert {item.title for item in review.items} == {"Writer", "Listener"}
    assert sorted(item.title for item in unplaced.items) == ["No window", "Terminal"]
    assert any("Terminal" in item.detail for item in build.items)
    assert any("Writer" in item.detail for item in build.items)
    assert layout.selected == before and layout.rooms.current is second
    desk.go(1)
    assert source.read() == (hub,)


def test_same_host_different_hubs_never_share_owners_or_frames() -> None:
    desk = _Desk()
    other = HubId(_HUB.hostname, 42)
    addresses = Mock(spec=AddressRendering)
    inventories = {
        _HUB: _inventory(),
        other: _inventory(_client("Other", "", "s-term")),
    }
    addresses.inventories.return_value = inventories
    source = HubConnections(addresses, desk.scenes, desk.tiles)
    hubs = source.read()
    assert len({hub.label for hub in hubs}) == 2
    assert len({hub.key for hub in hubs}) == 2
    local = next(hub for hub in hubs if hub.key == _HUB.wire_token)
    assert local.rooms[0].items[0].detail == "No current owner"
    del inventories[_HUB]
    (remaining,) = source.read()
    assert remaining.frames == 0
    assert remaining.rooms[0].items[0].title == "Other"
    inventories.clear()
    assert not source.read()


def test_docked_terminal_and_docked_output_have_different_assignments() -> None:
    desk = _Desk()
    layout = desk.tiles._layout
    desk.send("output")
    addresses = Mock(spec=AddressRendering)
    addresses.inventories.return_value = {_HUB: _inventory()}
    source = HubConnections(addresses, desk.scenes, desk.tiles)
    for name in ("output", "term"):
        frame = desk.scenes.frame(name, _HUB)
        assert frame is not None
        layout.select(frame.key)
        desk.tiles.apply(TileAction.DOCK_FRAME)
        desk.render()
    (hub,) = source.read()
    assert [(room.number, room.frames) for room in hub.rooms] == [(1, 1), (None, 1)]
    assert all("Docked" in room.items[0].detail for room in hub.rooms)


def test_missing_inventory_does_not_claim_zero_clients() -> None:
    desk = _Desk()
    addresses = Mock(spec=AddressRendering)
    addresses.inventories.return_value = {
        _HUB: HubInventory(available=False, transport="", clients=())
    }
    source = HubConnections(addresses, desk.scenes, desk.tiles)
    (before,) = source.read()
    assert before.clients is None
    assert before.rooms[0].items[0].detail == "Owner unavailable"
    desk.tiles.apply(MoveToRoom(2))
    desk.render()
    (after,) = source.read()
    assert after.rooms[0].number == 2


def test_anonymous_client_has_a_visible_name_and_short_hub_label() -> None:
    desk = _Desk()
    addresses = Mock(spec=AddressRendering)
    anonymous = InventoryClient("opaque", "", "", "", ())
    addresses.inventories.return_value = {HubId("north.lab", 42): _inventory(anonymous)}
    (hub,) = HubConnections(addresses, desk.scenes, desk.tiles).read()
    assert hub.label == "north"
    assert hub.rooms[0].items[0].title == "Unnamed client"
    assert "opaque" not in hub.rooms[0].details(hub.label)
