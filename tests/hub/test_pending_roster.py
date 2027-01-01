"""Pending membership counts for coverage without authorizing a new link."""

from __future__ import annotations

import asyncio
from pathlib import Path
from threading import Event
from typing import TYPE_CHECKING

import pytest

from punt_lux.hub.mesh.link.runtime import PendingRoster
from punt_lux.hub.mesh.roster_cache import RosterCache
from punt_lux.hub.mesh.roster_file import RosterFile
from punt_lux.hub.mesh.roster_handoff import RosterHandoff, RosterSession
from punt_lux.wire.mesh.roster import MeshPeer, MeshRoster
from punt_lux.wire.operations.room_frames import RoomFrames
from tests.hub.test_mesh_order import Offline
from tests.operations.test_peer_reads import SCOPE

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator


class Delayed:
    def __init__(self, path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.offline = Offline(path)
        self.a = self.offline.local
        self.b = self.offline.remote
        self.c = MeshPeer("c" * 32, "c.lan", "127.0.0.1", 9012)
        self.reader = RosterHandoff(path, "display")
        self.dial = RosterSession(self.offline.handoff, self.offline.choice)
        self.entered, self.release, self.saved = Event(), Event(), Event()
        original = RosterFile.replace

        def block(
            file: RosterFile, value: object, *, active: Callable[[], bool]
        ) -> None:
            self.entered.set()
            assert self.release.wait(5)
            original(file, value, active=active)
            if active():
                self.saved.set()

        monkeypatch.setattr(RosterFile, "replace", block)

    def pending(self, *peers: MeshPeer) -> None:
        ids = tuple(peer.instance_id for peer in peers)
        assert self.reader.read_roster("layout") == PendingRoster(ids)
        assert self.reader.current("layout") is None
        asyncio.run(self.offline.runtime._refresh())
        self.offline.check_disconnected()
        assert self.offline.frames.roster("layout") == dict.fromkeys(ids)
        listing = self.offline.reads.listing(SCOPE)
        assert isinstance(listing, RoomFrames) and listing.coverage == "partial"

    def persist(self, expected: MeshRoster) -> None:
        self.release.set()
        assert self.saved.wait(5)
        assert self.reader.current("layout") == expected


@pytest.fixture
def delayed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Delayed]:
    fixture = Delayed(tmp_path, monkeypatch)
    try:
        yield fixture
    finally:
        fixture.dial.close()
        fixture.release.set()
        fixture.dial._pool.shutdown(wait=True)


@pytest.mark.parametrize("missing", [True, False])
def test_pending_addition_counts_before_save(
    delayed: Delayed, tmp_path: Path, missing: bool
) -> None:
    if missing:
        next(tmp_path.glob("mesh-*.json")).rename(tmp_path / "old")
    latest = MeshRoster("layout", 2, (delayed.a, delayed.b, delayed.c))
    delayed.dial.submit(latest, lambda: True)
    assert delayed.entered.wait(5)
    delayed.pending(delayed.b, delayed.c)
    delayed.persist(latest)


@pytest.mark.parametrize("removed", ["remote", "local", "endpoint"])
def test_readd_needs_durable_introduction(delayed: Delayed, removed: str) -> None:
    a, b, c = delayed.a, delayed.b, delayed.c
    moved = MeshPeer(b.instance_id, b.hostname, b.host, b.port + 10)
    peers = {"remote": (a, c), "local": (b,), "endpoint": (a, moved)}[removed]
    delayed.dial.submit(MeshRoster("layout", 2, peers), lambda: True)
    assert delayed.entered.wait(5)
    assert delayed.reader.current("layout") is None
    latest = MeshRoster("layout", 3, (a, b))
    delayed.dial.submit(latest, lambda: True)
    delayed.pending(b)
    delayed.dial.close()
    delayed.pending(b)
    successor = RosterSession(delayed.reader, delayed.offline.choice)
    try:
        successor.submit(MeshRoster("layout", 2, (a, b)), lambda: True)
        successor.submit(latest, lambda: True)
        delayed.pending(b)
        delayed.persist(latest)
    finally:
        successor.close()
        delayed.release.set()
        successor._pool.shutdown(wait=True)


def test_retire_during_last_active_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    offline = Offline(tmp_path)
    dial = RosterSession(offline.handoff, offline.choice)
    original = RosterFile.replace
    checking, entered, release = Event(), Event(), Event()

    def at_commit(
        file: RosterFile, value: object, *, active: Callable[[], bool]
    ) -> None:
        checking.set()
        original(file, value, active=active)

    def active() -> bool:
        if checking.is_set():
            entered.set()
            assert release.wait(5)
        return True

    monkeypatch.setattr(RosterFile, "replace", at_commit)
    new = MeshPeer("c" * 32, "c.lan", "127.0.0.1", 9012)
    dial.submit(MeshRoster("layout", 2, (offline.local, new)), active)
    try:
        assert entered.wait(5)
    finally:
        dial.close()
        release.set()
        dial._pool.shutdown(wait=True)
    saved = RosterCache(tmp_path, "display").load("layout")
    assert saved is not None and saved.revision == 1
    assert offline.handoff.current("layout") is None


def test_equal_revision_conflict_never_falls_back(tmp_path: Path) -> None:
    offline = Offline(tmp_path)
    dial = RosterSession(offline.handoff, offline.choice)
    try:
        dial.submit(MeshRoster("layout", 1, (offline.local,)), lambda: True)
        assert offline.handoff.current("layout") is None
    finally:
        dial.close()
        dial._pool.shutdown(wait=True)
