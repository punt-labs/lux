"""A slow cache write must not hold the scene connection open."""

from collections.abc import Callable
from pathlib import Path
from threading import Event, Thread

import pytest

from punt_lux.hub.hub_instance import HubInstance
from punt_lux.hub.mesh.roster_file import RosterFile
from punt_lux.hub.mesh.roster_handoff import RosterHandoff, RosterSession
from punt_lux.wire.mesh.roster import MeshPeer, MeshRoster
from punt_lux.wire.model.messages.connect_message import MeshDeclaration


def test_retire_during_cache_save(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    peer = MeshPeer(HubInstance(tmp_path).instance_id(), "a.example", "127.0.0.1", 9080)
    owner = RosterHandoff(tmp_path, "display")
    choice = MeshDeclaration("join", peer, "layout", 1)
    owner.configure(choice)
    dial = RosterSession(owner, choice)
    entered, release, closed, done = Event(), Event(), Event(), Event()
    original = RosterFile.replace

    def delay(file: RosterFile, value: object, *, active: Callable[[], bool]) -> None:
        entered.set()
        release.wait(10)
        original(file, value, active=active)
        done.set()

    def retire() -> None:
        dial.close()
        closed.set()

    monkeypatch.setattr(RosterFile, "replace", delay)
    dial.submit(MeshRoster("layout", 1, (peer,)), lambda: True)
    assert entered.wait(5)
    stopping = Thread(target=retire)
    stopping.start()
    try:
        assert closed.wait(1)
    finally:
        release.set()
        stopping.join(5)
        assert done.wait(5)
    assert owner.current("layout") is None
