"""Verify durable direct-origin transfer and the shared failure/fix exchange."""

from __future__ import annotations

from contextlib import nullcontext
from pathlib import Path

import pytest

from punt_lux.hub.board_replica import BoardReplica, RowTransfer
from punt_lux.hub.room_board import BoardConflictError, BoardSeat, RoomBoard
from punt_lux.wire.mesh.inventory import InventoryEntry, InventoryScope
from punt_lux.wire.operations.board import BoardPost

ALICE = BoardSeat("ci-triage", "alice:1", "layout")
BOB = BoardSeat("ci-triage", "bob:2", "layout")
FAILURE = BoardPost(request_id="one", kind="failure", payload={"test": "test_parser"})


def test_direct_exchange(tmp_path: Path) -> None:
    a = RoomBoard(tmp_path / "a" / "board.db")
    b = RoomBoard(tmp_path / "b" / "board.db")
    failure = a.append(ALICE, FAILURE)
    scope = InventoryScope("layout", "ci-triage", failure.hub_id, "round")
    origin = BoardReplica(a, "layout", b.instance_id(), nullcontext)
    replica = BoardReplica(b, "layout", a.instance_id(), nullcontext)
    transfer = origin.export(scope, 1)
    assert replica.ingest(transfer)
    assert not replica.ingest(transfer)
    assert RoomBoard(b.path).read(BOB) == (failure,)
    fix = b.append(
        BOB,
        BoardPost(
            request_id="one",
            kind="proposed_fix",
            payload={"diff": "patch"},
            parent_id=failure.entry_id,
        ),
    )
    assert fix.sequence == failure.sequence == 1
    assert fix.hub_id != failure.hub_id
    assert origin.ingest(
        replica.export(InventoryScope("layout", "ci-triage", fix.hub_id, "round"), 1)
    )
    assert a.read(ALICE) == b.read(BOB) == (failure, fix)
    with pytest.raises(ValueError):
        replica.export(scope, 1)
    forged = RowTransfer(scope, InventoryEntry(1, "0" * 64), transfer.body)
    with pytest.raises(ValueError):
        replica.ingest(forged)
    with pytest.raises(ValueError):
        origin.ingest(transfer)
    altered = failure.model_copy(update={"room_id": "gold"})
    with pytest.raises(BoardConflictError):
        replica.ingest(
            RowTransfer.from_row(
                InventoryScope("layout", "gold", failure.hub_id, "round"), altered
            )
        )
    assert b.read(BOB) == (failure, fix)
