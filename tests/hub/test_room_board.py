"""Exercise durable Room rows without a Display or a network."""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import rfc8785

from punt_lux.hub.hub_instance import HubInstance
from punt_lux.hub.room_board import BoardConflictError, BoardSeat, RoomBoard
from punt_lux.wire.operations.board import BoardPost

ALICE = BoardSeat("blue", "alice:100", "first")
BOB = BoardSeat("blue", "bob:200", "first")
GOLD = BoardSeat("gold", "alice:100", "first")
FAILURE = BoardPost(request_id="r1", kind="failure", payload={"tests": ["x"]})


def test_clock_rollback_after_restart_preserves_cursor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "board.db"
    monkeypatch.setattr("punt_lux.hub.room_board.time.time_ns", lambda: 5000)
    first = RoomBoard(path).append(ALICE, FAILURE)
    monkeypatch.setattr("punt_lux.hub.room_board.time.time_ns", lambda: 1000)
    board = RoomBoard(path)
    second = board.append(BOB, FAILURE.model_copy(update={"request_id": "r2"}))
    assert board.page(ALICE, first.entry_id).rows == (second,)


def test_headless_origin_and_canonical_row(tmp_path: Path) -> None:
    board = RoomBoard(tmp_path / "board.db")
    row = board.append(ALICE, FAILURE)
    assert row.hub_id == HubInstance(tmp_path).instance_id()
    assert rfc8785.dumps(row.model_dump())
    other = BoardSeat("blue", "alice:100", layout_id="second")
    assert board.read(other) == ()
    assert board.append(other, FAILURE).sequence == 2
    assert board.read(ALICE) == (row,)


@pytest.mark.parametrize("replacement", ["invalid", "b" * 32])
def test_identity_fault_cannot_append_or_consume_a_sequence(
    tmp_path: Path, replacement: str
) -> None:
    board = RoomBoard(tmp_path / "board.db")
    first = board.append(ALICE, FAILURE)
    identity = tmp_path / "hub-instance-id"
    identity.write_text(replacement)
    second = BoardPost(request_id="r2", kind="note", payload={"status": "ready"})
    with pytest.raises(OSError, match="Hub identity unavailable"):
        board.append(ALICE, second)
    identity.write_text(first.hub_id)
    assert board.read(ALICE) == (first,)
    assert board.append(ALICE, second).sequence == 2


@pytest.mark.parametrize(
    "value",
    [2**53, -(2**53), "x" * (4 * 1024 * 1024)],
    ids=["above", "below", "oversize"],
)
def test_reject_nonportable_row(tmp_path: Path, value: int | str) -> None:
    board = RoomBoard(tmp_path / "board.db")
    invalid = BoardPost(request_id="bad", kind="note", payload={"nested": [value]})
    with pytest.raises(ValueError):
        board.append(ALICE, invalid)
    assert board.read(ALICE) == ()
    assert board.append(ALICE, FAILURE).sequence == 1


def test_acknowledgement_survives_abrupt_exit(tmp_path: Path) -> None:
    path = tmp_path / "board.db"
    child = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import os, sys
from pathlib import Path
from punt_lux.hub.room_board import BoardSeat, RoomBoard
from punt_lux.wire.operations.board import BoardPost
post = BoardPost(request_id='r1', kind='failure', payload={'tests':['x']})
row = RoomBoard(Path(sys.argv[1])).append(BoardSeat('blue','alice:100','first'), post)
print(row.entry_id, flush=True)
os._exit(17)
""",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "HOME": str(tmp_path)},
    )
    assert child.returncode == 17, child.stderr
    board = RoomBoard(path)
    (first,) = board.read(BOB)
    assert first.entry_id == child.stdout.strip()
    assert first == board.append(ALICE, FAILURE)
    assert first.author == ALICE.author
    assert board.read(GOLD) == ()
    for seat in [BOB, GOLD]:
        with pytest.raises(BoardConflictError):
            board.append(seat, FAILURE)
    with pytest.raises(BoardConflictError):
        board.append(ALICE, FAILURE.model_copy(update={"payload": {"new": True}}))
    fix = BoardPost(
        request_id="r2",
        kind="proposed_fix",
        payload={"patch": 3},
        parent_id=first.entry_id,
    )
    with pytest.raises(BoardConflictError):
        board.append(GOLD, fix)
    second = board.append(BOB, fix)
    assert second.author == BOB.author
    assert second.hub_id == first.hub_id
    assert second.sequence == first.sequence + 1 == 2
    assert board.read(ALICE) == (first, second)
    assert path.stat().st_mode & 0o077 == 0


def test_concurrent_replay_and_ties(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("punt_lux.hub.room_board.time.time_ns", lambda: 42)
    board = RoomBoard(tmp_path / "board.db")
    with ThreadPoolExecutor(4) as pool:
        writes = [pool.submit(board.append, ALICE, FAILURE) for _ in range(10)]
        rows = [write.result() for write in writes]
    assert rows == [rows[0]] * 10
    for n in range(2, 13):
        board.append(
            BOB,
            BoardPost(
                request_id=str(n),
                kind="correction",
                parent_id=rows[0].entry_id,
                payload={},
            ),
        )
    assert [r.sequence for r in board.read(ALICE)] == list(range(1, 13))
