"""Exercise Room board transactions against one SQLite store from two processes."""

from __future__ import annotations

import multiprocessing
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from pydantic import TypeAdapter

from punt_lux.hub.hub_instance import HubInstance
from punt_lux.hub.room_board import BoardConflictError, BoardSeat, RoomBoard
from punt_lux.wire.operations.board import BoardPost, BoardRow

if TYPE_CHECKING:
    from multiprocessing.synchronize import Barrier

ALICE = BoardSeat("blue", "alice:100", "first")
BOB = BoardSeat("blue", "bob:200", "first")
WAIT = 30

type Receipts = tuple[BoardRow | None, ...]

RECEIPTS = TypeAdapter[Receipts](tuple[BoardRow | None, ...])


def _note(request_id: str, text: str) -> BoardPost:
    return BoardPost(request_id=request_id, kind="note", payload={"text": text})


def _write_rounds(
    board_path: Path,
    seat: BoardSeat,
    posts: tuple[BoardPost, ...],
    start_round: Barrier,
    result_path: Path,
) -> None:
    board = RoomBoard(board_path)
    receipts: list[BoardRow | None] = []
    for post in posts:
        # Both writers must be ready before either starts this append, even on
        # the first round when neither the store nor its identity exists.
        start_round.wait()
        try:
            receipts.append(board.append(seat, post))
        except BoardConflictError:
            receipts.append(None)
    result_path.write_bytes(RECEIPTS.dump_json(tuple(receipts)))


def _race_writers(
    board_path: Path,
    alice_posts: tuple[BoardPost, ...],
    bob_posts: tuple[BoardPost, ...],
) -> tuple[Receipts, Receipts]:
    context = multiprocessing.get_context("spawn")
    start_round = context.Barrier(2, timeout=WAIT)
    alice_result = board_path.parent.parent / "alice.json"
    bob_result = board_path.parent.parent / "bob.json"
    writers = (
        context.Process(
            name="board-alice",
            target=_write_rounds,
            args=(board_path, ALICE, alice_posts, start_round, alice_result),
        ),
        context.Process(
            name="board-bob",
            target=_write_rounds,
            args=(board_path, BOB, bob_posts, start_round, bob_result),
        ),
    )
    try:
        for writer in writers:
            writer.start()
        for writer in writers:
            writer.join(timeout=WAIT)
            assert writer.exitcode == 0, f"{writer.name}: exit code {writer.exitcode}"
    finally:
        for writer in writers:
            if writer.is_alive():
                writer.kill()
                writer.join(timeout=WAIT)
            writer.close()
    return (
        RECEIPTS.validate_json(alice_result.read_bytes()),
        RECEIPTS.validate_json(bob_result.read_bytes()),
    )


def _winner(alice: BoardRow | None, bob: BoardRow | None) -> BoardRow:
    assert (alice is None) != (bob is None), (alice, bob)
    if alice is not None:
        assert alice.author == ALICE.author
        return alice
    assert bob is not None and bob.author == BOB.author
    return bob


def _assert_retries(
    seat: BoardSeat, posts: tuple[BoardPost, ...], receipts: Receipts
) -> dict[str, BoardRow | None]:
    first_results: dict[str, BoardRow | None] = {}
    for post, row in zip(posts, receipts, strict=True):
        first = first_results.setdefault(post.request_id, row)
        assert row == first, post.request_id
        if row is not None:
            assert row.author == seat.author
            assert row.post == post
    return first_results


def _assert_board_transactions(path: Path) -> None:
    same_post = _note("same-post", "reproduced the failure")
    alice_post = _note("different-post", "Alice's proposed diagnosis")
    bob_post = _note("different-post", "Bob's proposed diagnosis")
    alice_first = _note("alice-1", "Alice's first observation")
    alice_next = _note("alice-2", "Alice's second observation")
    bob_first = _note("bob-1", "Bob's first observation")
    bob_next = _note("bob-2", "Bob's second observation")

    # After the two conflicts and a pair of fresh writes, alternate a retry
    # from one writer with a fresh write from the other.
    alice_posts = (
        same_post,
        alice_post,
        alice_first,
        same_post,
        alice_next,
        alice_post,
        alice_first,
        alice_next,
    )
    bob_posts = (
        same_post,
        bob_post,
        bob_first,
        bob_next,
        same_post,
        bob_first,
        bob_post,
        bob_next,
    )
    alice, bob = _race_writers(path, alice_posts, bob_posts)

    first = _winner(alice[0], bob[0])
    second = _winner(alice[1], bob[1])
    assert (first.sequence, second.sequence) == (1, 2)

    alice_results = _assert_retries(ALICE, alice_posts, alice)
    bob_results = _assert_retries(BOB, bob_posts, bob)

    expected = [first, second]
    distinct = (
        alice_results[alice_first.request_id],
        alice_results[alice_next.request_id],
        bob_results[bob_first.request_id],
        bob_results[bob_next.request_id],
    )
    for row in distinct:
        assert row is not None
        expected.append(row)

    # A new RoomBoard reads the committed database after both writers exit.
    reopened = RoomBoard(path)
    hub_id = HubInstance(path.parent).instance_id()
    sequences = sorted(row.sequence for row in expected)
    assert sequences == list(range(1, len(expected) + 1))
    for row in expected:
        assert (row.layout_id, row.room_id) == (ALICE.layout_id, ALICE.room_id)
        assert row.hub_id == hub_id
        assert row.entry_id == f"{hub_id}:{row.sequence:019d}"
    blue_rows = tuple(sorted(expected, key=lambda row: (row.time_us, row.entry_id)))
    assert reopened.read(ALICE) == reopened.read(BOB) == blue_rows

    winner = ALICE if first.author == ALICE.author else BOB
    gold = BoardSeat("gold", winner.author, winner.layout_id)
    second_layout = BoardSeat(winner.room_id, winner.author, "second")
    assert reopened.read(gold) == reopened.read(second_layout) == ()
    assert reopened.append(winner, same_post) == first
    with pytest.raises(BoardConflictError, match="request ID unavailable"):
        reopened.append(gold, same_post)
    gold_note = reopened.append(gold, _note("gold", "visible only in Gold"))
    other_layout = reopened.append(second_layout, same_post)
    assert (gold_note.sequence, other_layout.sequence) == (
        len(expected) + 1,
        len(expected) + 2,
    )
    assert gold_note.hub_id == other_layout.hub_id == hub_id
    assert reopened.read(gold) == (gold_note,)
    assert reopened.read(second_layout) == (other_layout,)
    assert reopened.read(ALICE) == blue_rows


@pytest.mark.integration
def test_cold_open_with_contested_retries_and_distinct_writes(tmp_path: Path) -> None:
    # The spawn context's resource tracker lives as long as its parent. Keep
    # that parent short-lived so it cannot outlive pytest's stray-process check.
    scenario = subprocess.run(
        [
            sys.executable,
            "-m",
            "tests.hub.test_board_concurrency",
            str(tmp_path / "state" / "board.db"),
        ],
        cwd=Path(__file__).resolve().parents[2],
        capture_output=True,
        text=True,
        check=False,
        timeout=5 * WAIT,
    )
    assert scenario.returncode == 0, scenario.stderr


if __name__ == "__main__":
    _assert_board_transactions(Path(sys.argv[1]))
