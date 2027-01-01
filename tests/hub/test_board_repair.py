"""Exercise restart, sparse delivery, multi-peer isolation and conflict repair."""

from __future__ import annotations

import sqlite3
import subprocess
import sys
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path

import pytest

from punt_lux.hub.board_repair import BoardRepair
from punt_lux.hub.board_replica import BoardReplica, RowTransfer
from punt_lux.hub.board_snapshot import BoardEndpoint
from punt_lux.hub.room_board import BoardConflictError, BoardSeat, RoomBoard
from punt_lux.wire.mesh.inventory import InventoryScope
from punt_lux.wire.operations.board import BoardPost
from tests.hub.test_board_replica import ALICE, BOB, FAILURE


def test_process_exit_in_partial_round(tmp_path: Path) -> None:
    a = RoomBoard(tmp_path / "a" / "board.db")
    b = RoomBoard(tmp_path / "b" / "board.db")
    a.append(ALICE, FAILURE)
    a.append(BOB, BoardPost(request_id="two", kind="note", payload={}))
    child = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import os, sys
from pathlib import Path
from tests.hub.test_board_repair import endpoint, RoomBoard, BoardRepair, BoardEndpoint
left, right = [RoomBoard(Path(name)) for name in sys.argv[1:]]
commit = BoardEndpoint.ingest
def stop_after_commit(self, row):
    assert commit(self, row)
    os._exit(27)
BoardEndpoint.ingest = stop_after_commit
BoardRepair(endpoint(left,right),endpoint(right,left)).run()
""",
            str(a.path),
            str(b.path),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert child.returncode == 27, child.stderr
    assert len(b.read(BOB)) == 1
    assert a.coverage.report("layout").status == "Disconnected — updates may be missing"
    assert BoardRepair(endpoint(a, b), endpoint(b, a)).run() == 1
    assert a.read(ALICE) == b.read(BOB)
    assert [row.author for row in b.read(BOB)] == [ALICE.author, BOB.author]


@pytest.mark.parametrize("room", ["ci-triage", "another"])
def test_conflicting_evidence_survives_repair(tmp_path: Path, room: str) -> None:
    a = RoomBoard(tmp_path / "a" / "board.db")
    b = RoomBoard(tmp_path / "b" / "board.db")
    original = a.append(ALICE, FAILURE)
    forged = original.model_copy(update={"room_id": room, "author": "other"})
    scope = InventoryScope("layout", room, a.instance_id(), "earlier")
    target = endpoint(b, a)
    assert target.ingest(RowTransfer.from_row(scope, forged))
    with pytest.raises(BoardConflictError):
        BoardRepair(endpoint(a, b), target).run()
    assert b.read(replace(BOB, room_id=room)) == (forged,)
    assert a.read(ALICE) == (original,)
    assert a.coverage.report("layout").peers[0].conflict


def endpoint(local: RoomBoard, peer: RoomBoard) -> BoardEndpoint:
    return BoardEndpoint(BoardReplica(local, "layout", peer.instance_id(), nullcontext))


def test_local_append_follows_a_fast_peer_after_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a = RoomBoard(tmp_path / "a" / "board.db")
    b = RoomBoard(tmp_path / "b" / "board.db")
    monkeypatch.setattr("punt_lux.hub.room_board.time.time_ns", lambda: 9000)
    first = a.append(ALICE, FAILURE)
    assert BoardRepair(endpoint(a, b), endpoint(b, a)).run() == 1
    monkeypatch.setattr("punt_lux.hub.room_board.time.time_ns", lambda: 1000)
    local = RoomBoard(b.path).append(BOB, FAILURE)
    assert b.page(BOB, first.entry_id).rows == (local,)


def test_fast_peer_does_not_advance_unrelated_room_clocks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a = RoomBoard(tmp_path / "a" / "board.db")
    b = RoomBoard(tmp_path / "b" / "board.db")
    monkeypatch.setattr("punt_lux.hub.room_board.time.time_ns", lambda: 9000)
    a.append(ALICE, FAILURE)
    assert BoardRepair(endpoint(a, b), endpoint(b, a)).run() == 1
    monkeypatch.setattr("punt_lux.hub.room_board.time.time_ns", lambda: 1000)
    b.append(BOB, FAILURE)
    for seat in (replace(BOB, room_id="other"), replace(BOB, layout_id="other")):
        post = FAILURE.model_copy(update={"request_id": "other"})
        assert b.append(seat, post).time_us == 1


def test_older_replica_invalidates_a_continuation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a = RoomBoard(tmp_path / "a" / "board.db")
    b = RoomBoard(tmp_path / "b" / "board.db")
    monkeypatch.setattr("punt_lux.hub.room_board.time.time_ns", lambda: 1000)
    old = a.append(ALICE, FAILURE)
    monkeypatch.setattr("punt_lux.hub.room_board.time.time_ns", lambda: 9000)
    for n in range(129):
        b.append(BOB, FAILURE.model_copy(update={"request_id": str(n)}))
    cursor = b.page(BOB).next_after
    assert cursor
    scope = InventoryScope("layout", "ci-triage", old.hub_id, "round")
    assert endpoint(b, a).ingest(RowTransfer.from_row(scope, old))
    with pytest.raises(BoardConflictError, match="restart"):
        b.page(BOB, cursor)
    assert b.page(BOB).rows[0] == old


def test_sparse_heal_and_restart(tmp_path: Path) -> None:
    a = RoomBoard(tmp_path / "a" / "board.db")
    b = RoomBoard(tmp_path / "b" / "board.db")
    c = RoomBoard(tmp_path / "c" / "board.db")
    first = a.append(ALICE, FAILURE)
    for n in range(2, 131):
        a.append(BOB, BoardPost(request_id=str(n), kind="note", payload={"n": n}))
    source, target = endpoint(a, b), endpoint(b, a)
    scope = InventoryScope("layout", "ci-triage", first.hub_id, "one")
    pages = source.pages(scope, source.cut())
    assert [len(page.entries) for page in pages] == [128, 2]
    for n in (1, 3):
        assert target.ingest(source.export(scope, n))
    b = RoomBoard(b.path)
    b.append(
        BOB,
        BoardPost(
            request_id="fix",
            kind="proposed_fix",
            parent_id=first.entry_id,
            payload={"patch": "change parser"},
        ),
    )
    moved = BoardSeat("other", BOB.author, "layout")
    b.append(moved, FAILURE)
    pair = BoardRepair(source, endpoint(b, a))
    assert pair.run() == 130
    assert pair.run() == 0
    assert a.read(ALICE) == b.read(BOB)
    start = a.page(ALICE)
    assert (
        len(start.rows) == 128 and start.next_after == f"{start.rows[-1].entry_id}/128"
    )
    rest = a.page(ALICE, start.next_after)
    assert len(rest.rows) == 3 and rest.next_after is None
    assert rest == b.page(BOB, start.next_after)
    with pytest.raises(ValueError):
        b.page(moved, start.next_after)
    assert a.read(moved) == b.read(moved)
    assert len(b.read(moved)) == 1
    assert BoardRepair(endpoint(b, c), endpoint(c, b)).run() == 2
    assert len(c.read(ALICE)) == 1
    assert c.read(ALICE)[0].post.parent_id == first.entry_id
    a.append(ALICE, BoardPost(request_id="late", kind="note", payload={}))
    assert pair.run() == 1
    assert a.read(ALICE) == b.read(BOB)


def test_missing_origin_blocks_completion(tmp_path: Path) -> None:
    a = RoomBoard(tmp_path / "a" / "board.db")
    b = RoomBoard(tmp_path / "b" / "board.db")
    first = a.append(ALICE, FAILURE)
    pair = BoardRepair(endpoint(a, b), endpoint(b, a))
    assert pair.run() == 1
    with sqlite3.connect(a.path) as db:
        db.execute("DELETE FROM entries")
    with pytest.raises(BoardConflictError):
        pair.run()
    assert b.read(BOB) == (first,)
    assert a.read(ALICE) == ()
    assert b.coverage.report("layout").status == "Catching up"
    assert b.coverage.report("layout").peers[0].conflict
    with pytest.raises(BoardConflictError):
        a.append(ALICE, FAILURE)


def test_split_coverage_and_retained_history(tmp_path: Path) -> None:
    a = RoomBoard(tmp_path / "a" / "board.db")
    b = RoomBoard(tmp_path / "b" / "board.db")
    c = RoomBoard(tmp_path / "c" / "board.db")
    a.coverage.expect("layout", (b.instance_id(), c.instance_id()))
    assert a.coverage.report("layout").status == "Disconnected — updates may be missing"
    ab, ba = endpoint(a, b), endpoint(b, a)
    ab.start()
    assert a.coverage.report("layout").status == "Disconnected — updates may be missing"
    b.append(BOB, FAILURE)
    BoardRepair(ab, ba).run()
    assert a.coverage.report("layout").status == "Disconnected — updates may be missing"
    BoardRepair(endpoint(a, c), endpoint(c, a)).run()
    assert a.coverage.report("layout").status == "Connected"
    ab.disconnect()
    assert a.coverage.report("layout").status == "Disconnected — updates may be missing"
    with pytest.raises(ConnectionError):
        ab.complete()
    assert a.coverage.report("layout").status == "Disconnected — updates may be missing"
    a.append(ALICE, FAILURE)
    b.append(BOB, BoardPost(request_id="second", kind="note", payload={}))
    resumed = endpoint(a, b)
    resumed.start()
    assert a.coverage.report("layout").status == "Catching up"
    assert BoardRepair(resumed, ba).run() == 2
    ab.disconnect()
    assert a.coverage.report("layout").status == "Connected"
    assert a.read(ALICE) == b.read(BOB)
    a.coverage.expect("layout", ())
    assert a.coverage.report("layout").status == "local-only"
    assert len(a.read(ALICE)) == 3


def test_pinned_holes_and_late_revocation(tmp_path: Path) -> None:
    a = RoomBoard(tmp_path / "a" / "board.db")
    b = RoomBoard(tmp_path / "b" / "board.db")
    source, target = endpoint(a, b), endpoint(b, a)
    for n in range(3):
        a.append(ALICE, BoardPost(request_id=str(n), kind="note", payload={}))
    scope = InventoryScope("layout", ALICE.room_id, a.instance_id(), "one")
    target.ingest(source.export(scope, 3))
    pin = target.cut()
    target.ingest(source.export(scope, 1))
    assert [e.sequence for page in target.pages(scope, pin) for e in page.entries] == [
        3
    ]

    def revoked() -> nullcontext[None]:
        raise ConnectionError("retired")

    stale = BoardEndpoint(replace(target.link, hold=revoked))
    with pytest.raises(ConnectionError):
        stale.ingest(source.export(scope, 2))
    assert len(b.read(BOB)) == 2
    assert BoardRepair(source, target).run() == 1


def test_byte_budget_and_corrupt_identity(tmp_path: Path) -> None:
    a = RoomBoard(tmp_path / "a" / "board.db")
    for n in range(2):
        a.append(
            ALICE,
            BoardPost(request_id=str(n), kind="note", payload={"text": "x" * 2097152}),
        )
    first = a.page(ALICE)
    assert len(first.rows) == 1 and first.next_after
    assert len(a.page(ALICE, first.next_after).rows) == 1
    (a.path.parent / "hub-instance-id").write_text("0" * 32)
    with pytest.raises(OSError):
        a.append(ALICE, FAILURE)
