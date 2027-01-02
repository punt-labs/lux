"""Exercise the persistent roster and the token of each board session."""

from pathlib import Path
from typing import Final

import pytest

from punt_lux.hub.board_coverage import BoardRoster, BoardSession
from punt_lux.hub.room_board import RoomBoard

_OFFLINE: Final = "Disconnected — updates may be missing"


def test_roster_replacement(tmp_path: Path) -> None:
    board = RoomBoard(tmp_path / "board.db")
    roster = BoardRoster(board)
    a, b, c = (letter * 32 for letter in "abc")
    roster.expect("layout", (a, b))
    roster.expect("other", (a,))
    removed = BoardSession(board, "layout", a, "removed")
    retained = BoardSession(board, "layout", b, "retained")
    removed.start()
    retained.start()
    retained.mark("Catching up", conflict=True)
    roster.expect("layout", (b, c))
    first, second = roster.report("layout").peers
    assert first.peer_id == b and first.conflict
    assert second.peer_id == c and second.status == _OFFLINE
    with pytest.raises(ConnectionError, match="retired"):
        removed.mark("Connected")
    retained.mark("Connected")
    assert not roster.report("layout").peers[0].conflict
    roster.expect("layout", ())
    assert BoardRoster(RoomBoard(board.path)).report("layout").status == "local-only"
    assert roster.report("other").peers[0].peer_id == a


def test_disconnect_only_retires_current_session(tmp_path: Path) -> None:
    board = RoomBoard(tmp_path / "board.db")
    roster = BoardRoster(board)
    old = BoardSession(board, "layout", "b" * 32, "old")
    new = BoardSession(board, "layout", old.peer, "new")
    old.start()
    old.mark("Catching up", conflict=True)
    new.start()
    assert roster.report("layout").status == "Catching up"
    with pytest.raises(ConnectionError, match="retired"):
        old.mark("Connected")
    assert roster.report("layout").peers[0].conflict
    new.mark("Connected")
    old.mark(_OFFLINE)
    assert roster.report("layout").status == "Connected"
    new.mark(_OFFLINE, conflict=True)
    with pytest.raises(ConnectionError, match="retired"):
        new.mark("Connected")
    assert roster.report("layout").status == _OFFLINE
    assert roster.report("layout").peers[0].conflict
