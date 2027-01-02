"""Check Room access at operation time, independently of the UI."""

from __future__ import annotations

from contextlib import nullcontext
from pathlib import Path
from typing import TYPE_CHECKING

from punt_lux.hub.room_board import BoardSeat, RoomBoard
from punt_lux.kernel.client_host import ClientHost
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.board import BoardOperations
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations.board import BoardPost, LocalBoard
from punt_lux.wire.operations.common import OpError

if TYPE_CHECKING:
    import pytest


class Seats:
    """The fixture controls process lifetimes and placement independently."""

    def __init__(self) -> None:
        self.live: dict[Scope, BoardSeat] = {}

    def hold(self, scope: Scope) -> nullcontext[BoardSeat | None]:
        return nullcontext(self.live.get(scope))


def test_access_follows_the_writer(tmp_path: Path) -> None:
    seats = Seats()
    ops = BoardOperations(RoomBoard(tmp_path / "board.db"), seats)
    alice = Scope.observed(ConnectionId("alice"), ClientHost("127.0.0.1"))
    bob = Scope.observed(ConnectionId("bob"), ClientHost("127.0.0.1"))
    post = BoardPost(request_id="failure", kind="failure", payload={"test": "x"})
    assert isinstance(ops.read(scope=alice), OpError)
    assert isinstance(ops.append(post, scope=alice), OpError)
    seats.live[alice] = BoardSeat("blue", "process-1", "layout")
    seats.live[bob] = BoardSeat("blue", "process-2", "layout")
    foreign = Scope.observed(alice.connection_id, ClientHost("192.0.2.1"))
    for invalid in [foreign, Scope.on_behalf_of(alice.connection_id)]:
        assert isinstance(ops.read(scope=invalid), OpError)
        assert isinstance(ops.append(post, scope=invalid), OpError)
    receipt = ops.append(post, scope=alice)
    assert isinstance(receipt, LocalBoard)
    assert receipt.status == "local-only" and receipt.room_id == "blue"
    assert receipt.rows[0].author == "process-1"
    assert ops.read(scope=bob) == receipt
    assert isinstance(ops.append(post, scope=bob), OpError)
    seats.live[alice] = BoardSeat("gold", "process-1", "layout")
    assert ops.read(scope=alice) == LocalBoard(room_id="gold", rows=())
    assert isinstance(ops.append(post, scope=alice), OpError)
    assert isinstance(
        ops.append(post.model_copy(update={"request_id": "gold"}), scope=alice),
        LocalBoard,
    )
    assert ops.read(scope=bob) == receipt
    seats.live.clear()
    assert isinstance(ops.read(scope=alice), OpError)
    assert isinstance(ops.append(post, scope=bob), OpError)
    seats.live[bob] = BoardSeat("blue", "process-3", "layout")
    assert ops.read(scope=bob) == receipt


def test_storage_failure(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    seats = Seats()
    alice = Scope.observed(ConnectionId("alice"), ClientHost("127.0.0.1"))
    seats.live[alice] = BoardSeat("blue", "alice", "layout")
    path = tmp_path / "board.db"
    path.write_text("not a database")
    ops = BoardOperations(RoomBoard(path), seats)
    error = ops.read(scope=alice)
    assert isinstance(error, OpError) and error.code == "fault"
    assert "DatabaseError" in caplog.text
    assert "SQLITE_NOTADB" in caplog.text
    assert "read" in caplog.text
    assert str(path) not in caplog.text
