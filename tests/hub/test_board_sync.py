"""Drive both live board callbacks through one-slot queues."""

from __future__ import annotations

import asyncio
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import MagicMock, Mock

import pytest

from punt_lux.hub.board_replica import BoardReplica
from punt_lux.hub.board_snapshot import BoardEndpoint
from punt_lux.hub.board_sync import BoardSync
from punt_lux.hub.mesh.dispatch import BoardLink, MeshDispatch, _Window
from punt_lux.hub.mesh.link import RoomSession
from punt_lux.hub.private_database import PrivateDatabase
from punt_lux.hub.room_board import RoomBoard
from punt_lux.wire.mesh.hello import RoomHello
from punt_lux.wire.operations.board import BoardPost
from tests.hub.test_board_replica import ALICE, BOB, FAILURE


class Loop:
    commit_lock = threading.Lock()

    def __init__(
        self,
        own: str,
        peer: str,
        incoming: asyncio.Queue[bytes],
        outgoing: asyncio.Queue[bytes],
    ) -> None:
        self.peer = SimpleNamespace(instance_id=peer)
        self.local_hello = RoomHello("layout", "localhost", own, peer, 1, own * 2)
        self.hello = RoomHello("layout", "localhost", peer, own, 1, peer * 2)
        self.session_id = "nonce"
        self.incoming = incoming
        self.outgoing = outgoing

    def current(self) -> bool:
        return True

    async def send(self, data: bytes) -> None:
        assert 0 < len(data) <= 262143
        await self.outgoing.put(data)

    async def receive(self) -> bytes:
        return await self.incoming.get()


async def exchange(a: RoomBoard, b: RoomBoard) -> None:
    left: asyncio.Queue[bytes] = asyncio.Queue(1)
    right: asyncio.Queue[bytes] = asyncio.Queue(1)
    tasks = [
        asyncio.create_task(
            MeshDispatch(lambda _: {}, BoardSync(x))(
                cast("RoomSession", Loop(x.instance_id(), y.instance_id(), p, q))
            )
        )
        for x, y, p, q in ((a, b, left, right), (b, a, right, left))
    ]
    try:
        async with asyncio.timeout(20):
            while any(
                x.coverage.report("layout").status != "Connected" for x in (a, b)
            ):
                for task in tasks:
                    if task.done():
                        task.result()
                await asyncio.sleep(0.01)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


@pytest.mark.parametrize("complete", [False, True], ids=["start", "complete"])
def test_retired_coverage_writer_rolls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, complete: bool
) -> None:
    board = RoomBoard(tmp_path / "board.db")
    session = RoomSession(Mock(), Mock(), Mock(), Mock(), Mock(), float("inf"))

    def hold() -> nullcontext[None]:
        if session.retired:
            raise ConnectionError("retired board link")
        return nullcontext()

    replica = BoardReplica(board, "layout", "b" * 32, hold, session.commit_lock)
    endpoint = BoardEndpoint(replica)
    if complete:
        endpoint.start()
        endpoint.conflict()
    before = board.coverage.report("layout")
    waiting = threading.Event()
    original = PrivateDatabase.connect

    def traced(path: Path) -> sqlite3.Connection:
        db = original(path)

        def observe(sql: str) -> None:
            if sql.startswith(("INSERT INTO coverage", "UPDATE coverage")):
                waiting.set()

        db.set_trace_callback(observe)
        return db

    with ThreadPoolExecutor(max_workers=1) as pool:
        with board.connection() as writer:
            writer.execute("BEGIN IMMEDIATE")
            monkeypatch.setattr(PrivateDatabase, "connect", staticmethod(traced))
            result = pool.submit(endpoint.complete if complete else endpoint.start)
            assert waiting.wait(3)
            assert not session.commit_lock.locked()
            session.retire()
        with pytest.raises(ConnectionError, match="retired"):
            result.result(timeout=3)
    assert board.coverage.report("layout") == before


def test_authenticated_session_stays_pinned_through_replica_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a = RoomBoard(tmp_path / "a" / "board.db")
    b = RoomBoard(tmp_path / "b" / "board.db")
    a.append(ALICE, FAILURE)
    held: list[bool] = []
    coverage: list[tuple[bool, bool]] = []
    loop_thread = threading.get_ident()
    original = PrivateDatabase.connect

    def traced(path: Path) -> sqlite3.Connection:
        db = original(path)
        writing = False
        publishing = False

        def observe(sql: str) -> None:
            nonlocal writing, publishing
            if sql.startswith(
                ("INSERT INTO coverage", "UPDATE coverage SET state='Connected'")
            ):
                publishing = True
            if publishing and sql == "COMMIT":
                coverage.append(
                    (Loop.commit_lock.locked(), threading.get_ident() != loop_thread)
                )
                publishing = False
            if sql.startswith("INSERT INTO replicas"):
                writing = True
            if writing and sql == "COMMIT":
                held.append(Loop.commit_lock.locked())
                writing = False

        db.set_trace_callback(observe)
        return db

    monkeypatch.setattr(PrivateDatabase, "connect", staticmethod(traced))
    asyncio.run(exchange(a, b))
    assert held == [True]
    assert len(coverage) >= 4
    assert all(locked and off_loop for locked, off_loop in coverage), coverage


def test_retire_never_waits_for_a_database_lock_on_the_event_loop() -> None:
    session = RoomSession(Mock(), Mock(), Mock(), Mock(), Mock(), float("inf"))
    lock = MagicMock(spec=threading.Lock)
    object.__setattr__(session, "commit_lock", lock)
    session.retire()
    lock.__enter__.assert_not_called()
    lock.acquire.assert_not_called()
    assert session.retired


def test_cancel_closes_board_before_disconnect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    board = RoomBoard(tmp_path / "a" / "board.db")
    status: list[bool] = []

    async def cancel() -> None:
        session = Loop(board.instance_id(), "b" * 32, asyncio.Queue(), asyncio.Queue())
        link = BoardLink(
            cast("RoomSession", session), _Window(b"B", asyncio.Lock(), asyncio.Queue())
        )

        def observe(_endpoint: BoardEndpoint) -> None:
            status.append(link.current())

        monkeypatch.setattr(BoardEndpoint, "disconnect", observe)
        task = asyncio.create_task(BoardSync(board)(link))
        await asyncio.sleep(0)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(cancel())
    assert status == [False]


def test_callback_pair(tmp_path: Path) -> None:
    a = RoomBoard(tmp_path / "a" / "board.db")
    b = RoomBoard(tmp_path / "b" / "board.db")
    first = a.append(ALICE, FAILURE)
    asyncio.run(exchange(a, b))
    assert b.read(BOB) == (first,)
    fix = b.append(
        BOB,
        BoardPost(
            request_id="fix",
            kind="proposed_fix",
            parent_id=first.entry_id,
            payload={"diff": "x" * 300000},
        ),
    )
    asyncio.run(exchange(a, b))
    assert a.read(ALICE) == (first, fix)
    assert a.coverage.report("layout").status.startswith("Disconnected")
