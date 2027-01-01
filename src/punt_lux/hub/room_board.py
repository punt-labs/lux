"""Store immutable local Room rows independently of Display and session lifetime."""

from __future__ import annotations

import sqlite3
import time
import uuid
from contextlib import closing, contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from punt_lux.wire.operations.board import BoardPost, BoardRow

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path


class BoardConflictError(ValueError):
    """Refuse conflicting retries or links outside the current Room."""


@final
@dataclass(frozen=True, slots=True)
class BoardSeat:
    """Bind a stable Room to the process lifetime verified by local placement."""

    room_id: str
    author: str

    def replay(self, body: str, post: BoardPost) -> BoardRow:
        """Return an earlier receipt only to the same writer in this Room."""
        row = BoardRow.model_validate_json(body)
        if not row.matches(self.room_id, self.author, post):
            raise BoardConflictError("request ID unavailable")
        return row

    def issue(self, hub_id: str, sequence: int, post: BoardPost) -> BoardRow:
        """Assign the immutable, lexically sortable Hub and sequence pair."""
        return BoardRow(
            room_id=self.room_id,
            author=self.author,
            hub_id=hub_id,
            sequence=sequence,
            time_ns=time.time_ns(),
            entry_id=f"{hub_id}:{sequence:019d}",
            post=post,
        )


@final
@dataclass(frozen=True, slots=True)
class RoomBoard:
    """Commit each row and its sequence together before acknowledging it."""

    path: Path

    @contextmanager
    def _transaction(self) -> Generator[sqlite3.Connection]:
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path.touch(mode=0o600, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS entries (
                sequence INTEGER PRIMARY KEY, hub_id TEXT NOT NULL,
                request_id TEXT UNIQUE NOT NULL, entry_id TEXT UNIQUE NOT NULL,
                room_id TEXT NOT NULL, time_ns INTEGER NOT NULL, body TEXT NOT NULL
            )""")
            db.execute("""CREATE INDEX IF NOT EXISTS presentation
                ON entries(room_id, time_ns, entry_id)""")
            yield db

    def read(self, seat: BoardSeat) -> tuple[BoardRow, ...]:
        """Present only this Room's rows, ordered by time then ID."""
        with self._transaction() as db:
            rows = db.execute(
                "SELECT body FROM entries WHERE room_id=? ORDER BY time_ns, entry_id",
                (seat.room_id,),
            )
            return tuple(BoardRow.model_validate_json(body) for (body,) in rows)

    def append(self, seat: BoardSeat, post: BoardPost) -> BoardRow:
        """Serialize retries, parent validation and ID allocation in one transaction."""
        with self._transaction() as db:
            previous = db.execute(
                "SELECT body FROM entries WHERE request_id=?", (post.request_id,)
            ).fetchone()
            if previous:
                return seat.replay(previous[0], post)
            if (
                post.parent_id
                and not db.execute(
                    "SELECT 1 FROM entries WHERE room_id=? AND entry_id=?",
                    (seat.room_id, post.parent_id),
                ).fetchone()
            ):
                raise BoardConflictError("parent unavailable in this Room")
            last = db.execute(
                "SELECT hub_id, sequence FROM entries ORDER BY sequence DESC LIMIT 1"
            ).fetchone()
            hub, sequence = last or (uuid.uuid4().hex, 0)
            row = seat.issue(hub, sequence + 1, post)
            db.execute(
                "INSERT INTO entries VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    row.sequence,
                    hub,
                    post.request_id,
                    row.entry_id,
                    seat.room_id,
                    row.time_ns,
                    row.model_dump_json(),
                ),
            )
            return row
