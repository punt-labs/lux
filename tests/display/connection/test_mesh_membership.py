"""A missing connection never withdraws a store or grants a new consent."""

from pathlib import Path

import pytest

from punt_lux.display.connection.mesh_membership import MeshMembership
from punt_lux.wire.mesh.roster import MeshPeer
from punt_lux.wire.model.messages.connect_message import MeshDeclaration


def test_withdrawal_survives_restart(tmp_path: Path) -> None:
    peer = MeshPeer("a" * 32, "a.example", "127.0.0.1", 9999)
    directory = MeshMembership(tmp_path, "layout")
    join = MeshDeclaration("join", peer, "layout", 1)
    assert directory.apply(join).revision == 1
    assert directory.apply(join).revision == 1
    assert directory.apply(MeshDeclaration("withdraw", peer, "layout", 2)).peers == ()
    again = MeshMembership(tmp_path, "layout")
    with pytest.raises(ValueError):
        again.apply(join)
    with pytest.raises(ValueError):
        again.apply(MeshDeclaration("join", peer, "other", 3))
    with pytest.raises(ValueError):
        again.apply(
            MeshDeclaration(
                "join",
                MeshPeer(peer.instance_id, "b.example", "127.0.0.1", 9999),
                "layout",
                3,
            )
        )
    assert again.apply(MeshDeclaration("join", peer, "layout", 3)).revision == 3
