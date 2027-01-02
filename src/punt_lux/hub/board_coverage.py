"""Keep coverage separate from retained history and reset reachability on restart."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from typing import TYPE_CHECKING, final
from uuid import uuid4

from punt_lux.wire.operations.board import BoardCoverage, PeerCoverage

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.room_board import RoomBoard
    from punt_lux.wire.operations.board import PeerState

_BOOT = uuid4().hex


@final
@dataclass(frozen=True, slots=True)
class BoardRoster:
    """Project the validated roster into board status without deleting rows."""

    board: RoomBoard

    def layouts(self) -> tuple[str, ...]:
        """Recover expected layouts when the consent file is gone at startup."""
        if not self.board.path.exists():
            return ()
        with self.board.connection() as db:
            rows = db.execute("SELECT DISTINCT layout FROM coverage")
            return tuple(row[0] for row in rows)

    def expect(self, layout: str, peers: tuple[str, ...]) -> None:
        """Replace expected direct peers; keep unchanged sessions and conflicts."""
        if not peers:
            # A pending withdrawal may be waiting for the original Hub ID.
            # Never mint a replacement just to forget the layout's peers.
            with self.board.connection() as db:
                db.execute("DELETE FROM coverage WHERE layout=?", (layout,))
            return
        self._validate(peers)
        with self.board.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            known = db.execute(
                "SELECT peer FROM coverage WHERE layout=?", (layout,)
            ).fetchall()
            db.executemany(
                "DELETE FROM coverage WHERE layout=? AND peer=?",
                ((layout, p) for (p,) in known if p not in peers),
            )
            db.executemany(
                "INSERT OR IGNORE INTO coverage(layout,peer) VALUES (?,?)",
                ((layout, p) for p in peers),
            )

    def _validate(self, peers: tuple[str, ...]) -> None:
        if len(peers) > 64 or len(set(peers)) != len(peers):
            raise ValueError("invalid peer set")
        own = self.board.instance_id()
        if any(not re.fullmatch("[0-9a-f]{32}", p) or p == own for p in peers):
            raise ValueError("invalid peer identity")

    def report(self, layout: str) -> BoardCoverage:
        """Treat every session from another process lifetime as disconnected."""
        with self.board.connection() as db:
            rows = db.execute(
                "SELECT peer,boot,state,conflict FROM coverage "
                "WHERE layout=? ORDER BY peer",
                (layout,),
            )
            return BoardCoverage(
                peers=tuple(
                    PeerCoverage(
                        peer_id=peer,
                        status=state
                        if boot == _BOOT
                        else "Disconnected — updates may be missing",
                        conflict=bool(conflict),
                    )
                    for peer, boot, state, conflict in rows
                )
            )


@final
@dataclass(frozen=True, slots=True)
class BoardSession:
    """Update only the session that started this round."""

    board: RoomBoard
    layout: str
    peer: str
    token: str

    def start(
        self,
        *,
        commit: Callable[[sqlite3.Connection], None] = sqlite3.Connection.commit,
    ) -> None:
        """Expose a connected but unverified session before the first comparison."""
        with self.board.connection() as db:
            db.execute(
                """INSERT INTO coverage(layout,peer,boot,token,state)
                VALUES (?,?,?,?,'Catching up') ON CONFLICT(layout,peer)
                DO UPDATE SET boot=excluded.boot, token=excluded.token,
                state=excluded.state""",
                (self.layout, self.peer, _BOOT, self.token),
            )
            commit(db)

    def mark(
        self,
        state: PeerState,
        *,
        conflict: bool = False,
        commit: Callable[[sqlite3.Connection], None] = sqlite3.Connection.commit,
    ) -> None:
        """Retain a conflict through disconnect until a full comparison succeeds."""
        with self.board.connection() as db:
            updated = db.execute(
                """UPDATE coverage SET state=?,
                token=CASE WHEN ? THEN NULL ELSE token END,
                conflict=CASE WHEN ?='Connected' THEN 0 ELSE max(conflict,?) END
                WHERE layout=? AND peer=? AND token=? AND boot=?""",
                (
                    state,
                    state == "Disconnected — updates may be missing",
                    state,
                    int(conflict),
                    self.layout,
                    self.peer,
                    self.token,
                    _BOOT,
                ),
            )
            if not updated.rowcount and state == "Connected":
                raise ConnectionError("board session retired")
            commit(db)
