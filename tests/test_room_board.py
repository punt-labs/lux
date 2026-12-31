"""Exercise durable Room rows without a Display or a network."""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from pydantic import ValidationError

from punt_lux.hub.room_board import BoardConflictError, BoardSeat, RoomBoard
from punt_lux.wire.operations.board import BoardPost

ALICE = BoardSeat("blue", "alice:100")
BOB = BoardSeat("blue", "bob:200")
GOLD = BoardSeat("gold", "alice:100")
FAILURE = BoardPost(request_id="r1", kind="failure", payload={"tests": ["x"]})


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
row = RoomBoard(Path(sys.argv[1])).append(BoardSeat('blue','alice:100'), post)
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
        rows = list(pool.map(lambda _: board.append(ALICE, FAILURE), range(10)))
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


@pytest.mark.parametrize(
    "key", ["author", "room_id", "entry_id", "sequence", "hub_id", "time_ns"]
)
def test_no_forged_metadata(key: str) -> None:
    with pytest.raises(ValidationError):
        BoardPost.model_validate({**FAILURE.model_dump(), key: "forged"})
    with pytest.raises(ValidationError):
        BoardPost(request_id="r", kind="correction", payload={})
