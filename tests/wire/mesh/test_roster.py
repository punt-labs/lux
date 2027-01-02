"""Display-issued peer introductions."""

from ipaddress import IPv4Address

import pytest

from punt_lux.wire.mesh.roster import MeshPeer, MeshRoster
from punt_lux.wire.model.messages import message_from_dict, message_to_dict
from punt_lux.wire.model.messages.connect_message import (
    ConnectMessage,
    MeshDeclaration,
    MeshRosterMessage,
)


def test_display_wire() -> None:
    peer = MeshPeer("a" * 32, "hub.example", "10.0.0.1", 8433)
    expected = {
        "instance_id": "a" * 32,
        "hostname": "hub.example",
        "host": "10.0.0.1",
        "port": 8433,
    }
    assert "mesh" not in message_to_dict(ConnectMessage("hub", "hub", "token"))
    for action in (
        MeshDeclaration("join", peer, "layout", 1),
        MeshDeclaration("withdraw", peer, "layout", 2),
    ):
        connect = ConnectMessage(
            "hub", "hub", "token", hub_instance_id=peer.instance_id, mesh=action
        )
        assert message_from_dict(message_to_dict(connect)) == connect
        assert message_to_dict(connect)["mesh"] == {
            "version": 1,
            "layout_id": "layout",
            "action": action.action,
            "generation": action.generation,
            "peer": expected,
        }
    roster = MeshRosterMessage(MeshRoster("layout", 1, (peer,)))
    assert message_from_dict(message_to_dict(roster)) == roster
    assert message_to_dict(roster) == {
        "type": "mesh_roster",
        "roster": {
            "layout_id": "layout",
            "version": 1,
            "revision": 1,
            "peers": [expected],
        },
    }


def test_three_peers_round_trip() -> None:
    peers = tuple(
        MeshPeer(f"{i:032x}", f"h{i}.lan", f"10.1.2.{i}", 9090) for i in range(1, 4)
    )
    roster = MeshRoster("layout", 1, peers)
    assert MeshRoster.from_dict(roster.to_dict()) == roster
    assert roster.without(peers[0]) == MeshRoster("layout", 2, peers[1:])
    with pytest.raises(ValueError):
        roster.admit(MeshPeer(peers[0].instance_id, "foreign.lan", "10.1.2.4", 9090))
    with pytest.raises(ValueError):
        MeshRoster("layout", 2, peers + peers)


@pytest.mark.parametrize(
    "host",
    [str(IPv4Address(0)), "::", "8.8.8.8", "localhost", "169.254.1.1", "fc00::1%en0"],
)
def test_reject_address(host: str) -> None:
    with pytest.raises(ValueError):
        MeshPeer("a" * 32, "hub.lan", host, 9000)


def test_limit_and_distinct_same_host_listeners() -> None:
    nodes = tuple(
        MeshPeer(f"{i:032x}", "hub.lan", "127.0.0.1", 9000 + i) for i in range(65)
    )
    assert len(MeshRoster("layout", 1, nodes[:64]).peers) == 64
    with pytest.raises(ValueError):
        MeshRoster("layout", 1, nodes)
    with pytest.raises(ValueError):
        MeshRoster(
            "layout", 2, (nodes[0], MeshPeer("a" * 32, "hub.lan", "127.0.0.1", 9000))
        )
