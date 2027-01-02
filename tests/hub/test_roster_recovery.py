"""Observe failed Display cache writes from a separate Room runtime owner."""

import asyncio
from collections.abc import Callable, Iterator
from pathlib import Path
from threading import Event, current_thread

import pytest

from punt_lux.hub.board_sync import BoardSync
from punt_lux.hub.hub_instance import HubInstance
from punt_lux.hub.mesh.dispatch import MeshDispatch
from punt_lux.hub.mesh.link import MeshCredentials, Peer, RoomMesh, RoomSession
from punt_lux.hub.mesh.link.runtime import RoomRuntime
from punt_lux.hub.mesh.roster_cache import RosterCache
from punt_lux.hub.mesh.roster_file import RosterFile
from punt_lux.hub.mesh.roster_handoff import RosterHandoff, RosterSession
from punt_lux.hub.room_board import RoomBoard
from punt_lux.operations.peer_reads.peers import FrameRoster
from punt_lux.wire.mesh.roster import MeshPeer, MeshRoster
from punt_lux.wire.model.messages.connect_message import MeshDeclaration


@pytest.fixture
def dial(tmp_path: Path) -> Iterator[RosterSession]:
    ident = HubInstance(tmp_path).instance_id()
    local = MeshPeer(ident, "a.example", "127.0.0.1", 9080)
    remote = MeshPeer("b" * 32, "b.example", "127.0.0.1", 9081)
    owner = RosterHandoff(tmp_path, "display")
    choice = MeshDeclaration("join", local, "layout", 1)
    owner.configure(choice)
    owner.accept(choice, MeshRoster("layout", 1, (local, remote)), lambda: True)
    session = RosterSession(owner, choice)
    try:
        yield session
    finally:
        session.close()


@pytest.mark.parametrize("removed", ["remote", "local"])
def test_withdrawal_during_outage(
    tmp_path: Path, dial: RosterSession, monkeypatch: pytest.MonkeyPatch, removed: str
) -> None:
    reader = RosterHandoff(tmp_path, "display")
    cache = RosterCache(tmp_path, "display")
    previous = reader.current("layout")
    assert previous is not None
    latest = previous.without(previous.peers[int(removed == "remote")])
    failed, saved = Event(), Event()
    original = RosterFile.replace

    def once(file: RosterFile, value: object, *, active: Callable[[], bool]) -> None:
        if not failed.is_set():
            failed.set()
            raise OSError("disk full")
        original(file, value, active=active)
        saved.set()

    monkeypatch.setattr(RosterFile, "replace", once)
    dial.submit(latest, lambda: True)
    assert failed.wait(5)
    assert cache.load("layout") == previous
    assert reader.current("layout") == (latest if removed == "remote" else None)
    assert saved.wait(5)
    assert cache.load("layout", consent=1) == latest


def test_retry_without_resubmission(
    tmp_path: Path, dial: RosterSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved = Event()
    original = RosterFile.replace
    delays: list[float] = []
    wait = Event.wait

    def accelerate(event: Event, timeout: float | None = None) -> bool:
        if timeout and current_thread().name.startswith("lux-hub-roster"):
            delays.append(timeout)
            return event.is_set()
        return wait(event, timeout)

    def once(file: RosterFile, value: object, *, active: Callable[[], bool]) -> None:
        if len(delays) < 8:
            raise OSError("disk full")
        original(file, value, active=active)
        saved.set()

    monkeypatch.setattr(Event, "wait", accelerate)
    monkeypatch.setattr(RosterFile, "replace", once)
    latest = MeshRoster("layout", 2, (dial.declaration.peer,))
    dial.submit(latest, lambda: True)
    assert saved.wait(4)
    assert delays == [1, 2, 4, 8, 16, 30, 30, 30]
    assert RosterCache(tmp_path, "display").load("layout") == latest


@pytest.mark.parametrize("action", ["withdraw", "retire", "supersede"])
def test_interrupt_backoff(
    tmp_path: Path, dial: RosterSession, monkeypatch: pytest.MonkeyPatch, action: str
) -> None:
    waiting, interrupted, saved = Event(), Event(), Event()
    wait = Event.wait
    original = RosterFile.replace
    owner = RosterHandoff(tmp_path, "display")
    local = dial.declaration.peer
    latest = MeshRoster("layout", 3, (local,))

    def pause(event: Event, timeout: float | None = None) -> bool:
        if timeout and current_thread().name.startswith("lux-hub-roster"):
            waiting.set()
            if wait(event, 10):
                interrupted.set()
            return event.is_set()
        return wait(event, timeout)

    def outage(
        file: RosterFile, value: object, *, active: Callable[[], bool] = lambda: True
    ) -> None:
        if not waiting.is_set():
            raise OSError("disk full")
        original(file, value, active=active)
        saved.set()

    monkeypatch.setattr(Event, "wait", pause)
    monkeypatch.setattr(RosterFile, "replace", outage)
    dial.submit(MeshRoster("layout", 2, (local,)), lambda: True)
    assert waiting.wait(5)
    if action == "withdraw":
        owner.configure(MeshDeclaration("withdraw", local, "layout", 2))
        assert owner.current("layout") is None
    elif action == "retire":
        dial.close()
        assert owner.current("layout") == MeshRoster("layout", 2, (local,))
    else:
        dial.submit(latest, lambda: True)
        dial.submit(MeshRoster("layout", 2, ()), lambda: True)
        assert saved.wait(5)
    assert interrupted.wait(5)
    cached = RosterCache(tmp_path, "display").load("layout")
    assert cached is not None
    assert cached.revision == (3 if action == "supersede" else 1)


@pytest.mark.parametrize("removed", ["remote", "local"])
def test_runtime_drops_peer_before_storage_returns(
    tmp_path: Path, dial: RosterSession, monkeypatch: pytest.MonkeyPatch, removed: str
) -> None:
    reports: list[tuple[str, ...]] = []
    frames = FrameRoster()
    ready, cleared, release, finished = Event(), Event(), Event(), Event()

    class Handler:
        async def __call__(self, session: RoomSession) -> None:
            pytest.fail("unexpected connection")

        def expect(self, layout: str, peers: tuple[str, ...]) -> None:
            frames.expect(layout, peers)
            reports.append(peers)
            (ready if peers else cleared).set()

    async def offline(mesh: RoomMesh, peer: Peer | None = None) -> None:
        await asyncio.Event().wait()

    def blocked(file: RosterFile, value: object, *, active: Callable[[], bool]) -> None:
        release.wait(10)
        finished.set()
        raise OSError("disk full")

    monkeypatch.setattr(RoomMesh, "_listen", offline)
    monkeypatch.setattr(RoomMesh, "_dial", offline)
    monkeypatch.setattr(RosterFile, "replace", blocked)
    ca = tmp_path / "ca"
    ca.write_bytes(b"offline")
    reader = RosterHandoff(tmp_path, "display")

    async def run() -> None:
        runtime = RoomRuntime(reader, MeshCredentials(ca, ca, ca), Handler())
        task = asyncio.create_task(runtime.run())
        try:
            assert await asyncio.to_thread(ready.wait, 5)
            assert frames("layout") == ("b" * 32,)
            peers = (dial.declaration.peer,) if removed == "remote" else ()
            dial.submit(MeshRoster("layout", 2, peers), lambda: True)
            assert await asyncio.to_thread(cleared.wait, 5)
            assert reports == [("b" * 32,), ()]
            assert frames("layout") == ()
            assert not finished.is_set()
        finally:
            release.set()
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())
    assert finished.wait(5)


@pytest.mark.parametrize(
    "loss", ["consent", "local", "withdraw", "outage", "identity", "roster"]
)
def test_restart_coverage(
    tmp_path: Path, dial: RosterSession, loss: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    reader = RosterHandoff(tmp_path, "display")
    board = RoomBoard(tmp_path / "board.db")
    board.coverage.expect("layout", ("b" * 32,))
    if loss == "consent":
        next(tmp_path.glob("consent-*.json")).rename(tmp_path / "saved")
    elif loss == "local":
        reader.accept(dial.declaration, MeshRoster("layout", 2, ()), lambda: True)
    elif loss == "withdraw":
        reader.configure(
            MeshDeclaration("withdraw", dial.declaration.peer, "layout", 2)
        )
    elif loss == "identity":
        (tmp_path / "hub-instance-id").write_bytes(b"unavailable")
    elif loss == "roster":
        next(tmp_path.glob("mesh-*.json")).rename(tmp_path / "saved")
    else:
        next(tmp_path.glob("mesh-*.json")).write_bytes(b"invalid")
    ca = tmp_path / "ca"
    ca.write_bytes(b"offline")
    runtime = RoomRuntime(
        reader, MeshCredentials(ca, ca, ca), MeshDispatch(board=BoardSync(board))
    )
    if loss in {"outage", "identity"}:

        def unexpected(
            dispatch: MeshDispatch, layout: str, peers: tuple[str, ...]
        ) -> None:
            pytest.fail("transient outage changed the expected peer set")

        monkeypatch.setattr(MeshDispatch, "expect", unexpected)
        with pytest.raises((OSError, ValueError)):
            asyncio.run(runtime._refresh())
        report = board.coverage.report("layout")
        assert report.status == "Disconnected — updates may be missing"
    else:
        asyncio.run(runtime._refresh())
        assert board.coverage.report("layout").status == "local-only"


def test_withdrawal_overtakes_roster_write(
    tmp_path: Path, dial: RosterSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    reader = RosterHandoff(tmp_path, "display")
    entered, release = Event(), Event()
    reports: list[tuple[str, ...]] = []

    class Handler:
        async def __call__(self, session: RoomSession) -> None:
            pytest.fail("unexpected connection")

        def expect(self, layout: str, peers: tuple[str, ...]) -> None:
            if peers:
                entered.set()
                assert release.wait(5)
            reports.append(peers)

    async def offline(mesh: RoomMesh, peer: Peer | None = None) -> None:
        await asyncio.Event().wait()

    monkeypatch.setattr(RoomMesh, "_listen", offline)
    monkeypatch.setattr(RoomMesh, "_dial", offline)
    ca = tmp_path / "ca"
    ca.write_bytes(b"offline")
    runtime = RoomRuntime(reader, MeshCredentials(ca, ca, ca), Handler())

    async def run() -> None:
        refresh = asyncio.create_task(runtime._refresh())
        try:
            assert await asyncio.to_thread(entered.wait, 5)
            await runtime.suspend()
            next(tmp_path.glob("consent-*.json")).rename(tmp_path / "saved")
            runtime._wake.clear()
            change = asyncio.create_task(runtime.changed())
            await asyncio.wait_for(runtime._wake.wait(), 5)
        finally:
            release.set()
        await asyncio.gather(refresh, change)
        assert reports == [("b" * 32,), ()]

    asyncio.run(run())
