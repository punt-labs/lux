"""Exercise offline coverage and withdrawal against the actual board and reader."""

from __future__ import annotations

import asyncio
from pathlib import Path
from threading import Event
from typing import TYPE_CHECKING

import pytest

from punt_lux.hub.board_sync import BoardSync
from punt_lux.hub.hub_instance import HubInstance
from punt_lux.hub.mesh.dispatch import MeshDispatch
from punt_lux.hub.mesh.link import MeshCredentials, Peer, RoomMesh
from punt_lux.hub.mesh.link.runtime import RoomRuntime
from punt_lux.hub.mesh.roster_handoff import RosterHandoff, RosterSession
from punt_lux.hub.room_board import RoomBoard
from punt_lux.operations.peer_reads.exchange import PeerReads
from punt_lux.operations.peer_reads.peers import FramePeers, FrameRoster
from punt_lux.operations.room_reads import RoomReads
from punt_lux.wire.mesh.roster import MeshPeer, MeshRoster
from punt_lux.wire.model.messages.connect_message import MeshDeclaration
from punt_lux.wire.operations.room_frames import RoomFrames
from tests.operations.test_peer_reads import SCOPE, Pair

if TYPE_CHECKING:
    from collections.abc import Callable


class Offline:
    def __init__(self, path: Path) -> None:
        self.local = MeshPeer(
            HubInstance(path).instance_id(), "a.lan", "127.0.0.1", 9010
        )
        self.remote = MeshPeer("b" * 32, "b.lan", "127.0.0.1", 9011)
        self.choice = MeshDeclaration("join", self.local, "layout", 1)
        self.handoff = RosterHandoff(path, "display")
        self.handoff.configure(self.choice)
        roster = MeshRoster("layout", 1, (self.local, self.remote))
        self.handoff.accept(self.choice, roster, lambda: True)
        self.board = RoomBoard(path / "board.db")
        pair = Pair()
        self.frames = FramePeers(pair.owner, FrameRoster())
        self.reads = RoomReads(
            pair.reader.display,
            pair.reader,
            PeerReads(lambda _: pair.seat, self.frames.roster),
        )
        ca = path / "ca"
        ca.write_bytes(b"offline")
        self.runtime = RoomRuntime(
            self.handoff,
            MeshCredentials(ca, ca, ca),
            MeshDispatch(board=BoardSync(self.board), reads=self.frames),
        )

    def check_partial(self, peer: MeshPeer) -> None:
        listing = self.reads.listing(SCOPE)
        assert isinstance(listing, RoomFrames) and listing.coverage == "partial"
        assert self.frames.roster("layout") == {peer.instance_id: None}
        report = self.board.coverage.report("layout")
        assert report.status == "Disconnected — updates may be missing"
        assert [p.peer_id for p in report.peers] == [peer.instance_id]

    def check_disconnected(self) -> None:
        assert self.runtime._mesh is None
        assert self.handoff.current("layout") is None


@pytest.fixture
def offline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Offline:
    async def disconnected(mesh: RoomMesh, peer: Peer | None = None) -> None:
        await asyncio.Event().wait()

    monkeypatch.setattr(RoomMesh, "_listen", disconnected)
    monkeypatch.setattr(RoomMesh, "_dial", disconnected)
    return Offline(tmp_path)


@pytest.mark.parametrize("fail", [False, True])
def test_cancelled_write_stays_serialized(
    offline: Offline,
    monkeypatch: pytest.MonkeyPatch,
    fail: bool,
    caplog: pytest.LogCaptureFixture,
) -> None:
    started, release = Event(), Event()
    original = BoardSync.expect

    def delayed(sync: BoardSync, layout: str, peers: tuple[str, ...]) -> None:
        if peers:
            started.set()
            assert release.wait(5)
            if fail:
                raise OSError("board unavailable")
        original(sync, layout, peers)

    monkeypatch.setattr(BoardSync, "expect", delayed)

    async def run() -> None:
        runtime = offline.runtime
        worker = asyncio.create_task(runtime.run())
        try:
            assert await asyncio.to_thread(started.wait, 5)
            await runtime.suspend()
            offline.handoff.configure(
                MeshDeclaration("withdraw", offline.local, "layout", 2)
            )
            worker.cancel("shutdown")
            await asyncio.sleep(0)
            worker.cancel()
            await asyncio.sleep(0)
            change = asyncio.create_task(runtime.changed())
            runtime._wake.clear()
            await asyncio.wait_for(runtime._wake.wait(), 5)
            assert not worker.done()
        finally:
            release.set()
        with pytest.raises(asyncio.CancelledError, match="shutdown"):
            await worker
        await change

    asyncio.run(run())
    assert offline.board.coverage.layouts() == ()
    assert not offline.frames.roster("layout")
    assert ("coverage write failed during cancellation" in caplog.text) == fail


@pytest.mark.parametrize("removed", [False, True])
def test_pending_replacement_cannot_connect(
    offline: Offline, monkeypatch: pytest.MonkeyPatch, removed: bool
) -> None:
    started, release, saved = Event(), Event(), Event()
    original = RosterHandoff.accept

    def delayed(
        owner: RosterHandoff,
        choice: MeshDeclaration,
        roster: MeshRoster,
        active: Callable[[], bool],
    ) -> None:
        started.set()
        assert release.wait(5)
        original(owner, choice, roster, active)
        saved.set()

    monkeypatch.setattr(RosterHandoff, "accept", delayed)
    new = MeshPeer("c" * 32, "c.lan", "127.0.0.1", 9012)
    dial = RosterSession(offline.handoff, offline.choice)

    async def run() -> None:
        runtime = offline.runtime
        await runtime._refresh()
        offline.check_partial(offline.remote)
        peers = (new,) if removed else (offline.local, new)
        dial.submit(MeshRoster("layout", 2, peers), lambda: True)
        try:
            assert await asyncio.to_thread(started.wait, 5)
            await runtime._refresh()
            offline.check_disconnected()
            if removed:
                assert not offline.frames.roster("layout")
                assert not offline.board.coverage.layouts()
            else:
                offline.check_partial(new)
        finally:
            release.set()
        assert await asyncio.to_thread(saved.wait, 5)
        await runtime._refresh()
        if removed:
            offline.check_disconnected()
        else:
            mesh = runtime._mesh
            assert mesh is not None and mesh.remote_ids() == (new.instance_id,)
        await runtime.suspend()

    try:
        asyncio.run(run())
    finally:
        dial.close()


def test_restart_outage_restores_coverage_only(
    offline: Offline, tmp_path: Path
) -> None:
    offline.board.coverage.expect("layout", (offline.remote.instance_id,))
    cache = next(tmp_path.glob("mesh-*.json"))
    original = cache.read_bytes()
    cache.write_bytes(b"invalid")

    async def run() -> None:
        runtime = offline.runtime
        with pytest.raises(ValueError):
            await runtime._refresh()
        offline.check_disconnected()
        offline.check_partial(offline.remote)
        cache.write_bytes(original)
        await runtime._refresh()
        assert runtime._mesh is not None
        await runtime.suspend()

    asyncio.run(run())


def test_board_outage_does_not_hide_validated_peers(
    offline: Offline, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unavailable(_board: BoardSync) -> tuple[str, ...]:
        raise OSError("board unavailable")

    async def run() -> None:
        with monkeypatch.context() as failure:
            failure.setattr(BoardSync, "expected_layouts", unavailable)
            with pytest.raises(OSError, match="board unavailable"):
                await offline.runtime._refresh()
            listing = offline.reads.listing(SCOPE)
            assert isinstance(listing, RoomFrames) and listing.coverage == "partial"
        await offline.runtime._refresh()
        offline.check_partial(offline.remote)
        await offline.runtime.suspend()

    asyncio.run(run())


def test_failed_choice_read_wakes_withdrawal_recovery(
    offline: Offline, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unavailable(_handoff: RosterHandoff) -> None:
        raise OSError("consent unavailable")

    async def run() -> None:
        runtime = offline.runtime
        await runtime._refresh()
        await runtime.suspend()
        offline.handoff.configure(
            MeshDeclaration("withdraw", offline.local, "layout", 2)
        )
        runtime._wake.clear()
        with monkeypatch.context() as failure:
            failure.setattr(RosterHandoff, "choice", property(unavailable))
            with pytest.raises(OSError, match="consent unavailable"):
                await runtime.changed()
        assert runtime._wake.is_set() and not runtime._suspended
        runtime._wake.clear()
        await runtime._refresh()
        assert not offline.frames.roster("layout")
        assert not offline.board.coverage.layouts()

    asyncio.run(run())


def test_old_layout_cleanup_keeps_current_frame_peers(offline: Offline) -> None:
    offline.board.coverage.expect("previous", ("d" * 32,))

    async def run() -> None:
        try:
            for _ in range(2):
                await offline.runtime._refresh()
                assert offline.board.coverage.layouts() == ("layout",)
                offline.check_partial(offline.remote)
            offline.handoff.configure(
                MeshDeclaration("withdraw", offline.local, "layout", 2)
            )
            await offline.runtime.changed()
            assert not offline.frames.roster("layout")
            assert not offline.board.coverage.layouts()
        finally:
            await offline.runtime.suspend()

    asyncio.run(run())


def test_previous_layout_cleared_after_restart(offline: Offline) -> None:
    offline.board.coverage.expect("layout", (offline.remote.instance_id,))
    offline.handoff.configure(MeshDeclaration("withdraw", offline.local, "layout", 2))
    offline.handoff.configure(MeshDeclaration("join", offline.local, "other", 3))
    asyncio.run(offline.runtime._refresh())
    assert offline.board.coverage.layouts() == ()
