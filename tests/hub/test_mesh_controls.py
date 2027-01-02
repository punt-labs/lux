"""Owner-only controls and the local veto when both withdrawal saves fail."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from punt_lux.hub.hub_instance import HubInstance
from punt_lux.hub.mesh.mesh_control import MeshControl
from punt_lux.hub.mesh.roster_file import RosterFile
from punt_lux.hub.mesh.roster_handoff import RosterHandoff
from punt_lux.hub.mesh.roster_intent import RosterIntent
from punt_lux.wire.mesh.roster import MeshPeer, MeshRoster
from punt_lux.wire.model.messages.connect_message import MeshDeclaration

if TYPE_CHECKING:
    from pathlib import Path
    from threading import Timer


@pytest.mark.parametrize("action", ["join", "withdraw"])
def test_durable_consent_cannot_target_another_local_store(
    tmp_path: Path, action: str
) -> None:
    mine = HubInstance(tmp_path).instance_id()
    sibling = HubInstance(tmp_path / "other").instance_id()
    handoff = RosterHandoff(tmp_path, "authority")
    first = MeshDeclaration(
        "join", MeshPeer(mine, "host.example", "127.0.0.1", 8444), "layout", 1
    )
    handoff.configure(first)
    with pytest.raises(ValueError):
        handoff.configure(
            MeshDeclaration(
                "join" if action == "join" else "withdraw",
                MeshPeer(sibling, "host.example", "127.0.0.1", 8445),
                "layout",
                2,
            )
        )
    assert handoff.declaration(mine, "host.example") == first


def test_in_memory_withdrawal_warns_and_retries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    handoff = RosterHandoff(tmp_path, "display")
    peer = MeshPeer(HubInstance(tmp_path).instance_id(), "hub.lan", "127.0.0.1", 9300)
    join = MeshDeclaration("join", peer, "layout", 1)
    handoff.configure(join)
    roster = MeshRoster("layout", 1, (peer,))
    handoff.accept(join, roster, lambda: True)
    assert handoff.current("layout") == roster
    timers: list[Timer] = []
    calls: list[object] = []

    def fail(_file: RosterFile, value: object) -> None:
        calls.append(value)
        raise OSError("read only")

    def capture(timer: Timer) -> None:
        timers.append(timer)

    monkeypatch.setattr(RosterIntent, "_pending", {})
    with monkeypatch.context() as failed:
        failed.setattr("punt_lux.hub.mesh.roster_intent.Timer.start", capture)
        failed.setattr(RosterFile, "replace", fail)
        handoff.configure(MeshDeclaration("withdraw", peer, "layout", 2))
        assert handoff.current("layout") is None
        assert len(calls) == 2
        assert "restart may restore" in handoff.warning
        response = MeshControl(tmp_path, "display").execute({"action": "status"})
        assert response.startswith("Warning: Room sharing off.")
        assert "restart may restore" in response
        assert len(timers) == 1
    timers[0].run()
    assert not handoff.warning
    monkeypatch.setattr(RosterIntent, "_pending", {})
    restored = RosterHandoff(tmp_path, "display")
    assert restored.current("layout") is None
    assert restored.declaration(peer.instance_id, peer.hostname) == MeshDeclaration(
        "withdraw", peer, "layout", 2
    )
