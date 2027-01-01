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
    peer = MeshPeer("one", "hub.example", "10.0.0.1", 8433)
    for action in (MeshDeclaration("join", peer), MeshDeclaration("withdraw", peer)):
        connect = ConnectMessage(
            "hub", "hub", "token", hub_instance_id="one", mesh=action
        )
        assert message_from_dict(message_to_dict(connect)) == connect
    roster = MeshRosterMessage(MeshRoster("layout", 1, (peer,)))
    assert message_from_dict(message_to_dict(roster)) == roster


def test_three_peers_round_trip() -> None:
    peers = tuple(
        MeshPeer(str(i), f"h{i}.lan", f"10.1.2.{i}", 9090) for i in range(1, 4)
    )
    roster = MeshRoster("layout", 1, peers)
    assert MeshRoster.from_dict(roster.to_dict()) == roster
    assert roster.without(peers[0]) == MeshRoster("layout", 2, peers[1:])
    with pytest.raises(ValueError):
        roster.admit(MeshPeer("1", "foreign.lan", "10.1.2.4", 9090))
    with pytest.raises(ValueError):
        MeshRoster("layout", 2, peers + peers)


@pytest.mark.parametrize(
    "host",
    [str(IPv4Address(0)), "::", "8.8.8.8", "localhost", "169.254.1.1", "fc00::1%en0"],
)
def test_reject_address(host: str) -> None:
    with pytest.raises(ValueError):
        MeshPeer("node", "hub.lan", host, 9000)
