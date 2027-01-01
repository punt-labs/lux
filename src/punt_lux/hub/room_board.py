"""Store immutable local Room rows independently of Display and session lifetime."""

from __future__ import annotations

import sqlite3
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, final

import rfc8785

from punt_lux.hub.hub_instance import HubInstance
from punt_lux.wire.operations.board import BoardPost, BoardRow

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path


class BoardConflictError(ValueError):
    """Refuse conflicting retries or links outside the current Room."""


class InvalidBoardRowError(ValueError):
    """Refuse a row that cannot participate in Room exchange."""


@final
class CanonicalRow:
    """Apply the Room exchange admission rules to a complete immutable row."""

    __slots__ = ()

    @staticmethod
    def encode(row: BoardRow) -> bytes:
        """Return at most four MiB of reproducible RFC 8785 JSON."""
        try:
            body = rfc8785.dumps(row.model_dump())
            if len(body) > 4 * 1024 * 1024:
                raise InvalidBoardRowError("canonical row exceeds 4 MiB")
            # Integral floats can become integers outside the interoperable range.
            if rfc8785.dumps(BoardRow.model_validate_json(body).model_dump()) != body:
                raise InvalidBoardRowError("row cannot round-trip as canonical JSON")
            return body
        except rfc8785.CanonicalizationError as exc:
            raise InvalidBoardRowError(
                "row is outside the RFC 8785 JSON domain"
            ) from exc


@final
@dataclass(frozen=True, slots=True)
class BoardSeat:
    """Bind a stable Room to the process lifetime verified by local placement."""

    room_id: str
    author: str
    layout_id: str

    def replay(self, body: bytes, post: BoardPost) -> BoardRow:
        """Return an earlier receipt only to the same writer in this Room."""
        row = BoardRow.model_validate_json(body)
        candidate = row.model_copy(
            update={
                "layout_id": self.layout_id,
                "room_id": self.room_id,
                "author": self.author,
                "post": post,
            }
        )
        if CanonicalRow.encode(candidate) != body:
            raise BoardConflictError("request ID unavailable")
        return row

    def issue(self, hub_id: str, sequence: int, post: BoardPost) -> BoardRow:
        """Assign the immutable, lexically sortable Hub and sequence pair."""
        return BoardRow(
            layout_id=self.layout_id,
            room_id=self.room_id,
            author=self.author,
            hub_id=hub_id,
            sequence=sequence,
            time_us=time.time_ns() // 1000,
            entry_id=f"{hub_id}:{sequence:019d}",
            post=post,
        )


@final
@dataclass(frozen=True, slots=True)
class RoomBoard:
    """Commit each row and its sequence together before acknowledging it."""

    path: Path

    @contextmanager
    def _connection(self) -> Generator[sqlite3.Connection]:
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path.touch(mode=0o600, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("""CREATE TABLE IF NOT EXISTS entries (
                sequence INTEGER PRIMARY KEY, hub_id TEXT NOT NULL,
                request_id TEXT NOT NULL, entry_id TEXT UNIQUE NOT NULL,
                layout_id TEXT NOT NULL, room_id TEXT NOT NULL,
                time_us INTEGER NOT NULL, body BLOB NOT NULL,
                UNIQUE(layout_id, request_id)
            )""")
            db.execute("""CREATE INDEX IF NOT EXISTS presentation
                ON entries(layout_id, room_id, time_us, entry_id)""")
            yield db

    def read(self, seat: BoardSeat) -> tuple[BoardRow, ...]:
        """Present only this Room's rows, ordered by time then ID."""
        with self._connection() as db:
            rows = db.execute(
                "SELECT body FROM entries WHERE layout_id=? AND room_id=? "
                "ORDER BY time_us, entry_id",
                (seat.layout_id, seat.room_id),
            ).fetchall()
        return tuple(BoardRow.model_validate_json(body) for (body,) in rows)

    def _origin(self, db: sqlite3.Connection) -> tuple[str, int]:
        hub = HubInstance(self.path.parent).instance_id()
        last = db.execute(
            "SELECT hub_id, sequence FROM entries ORDER BY sequence DESC LIMIT 1"
        ).fetchone()
        if not hub or (last and last[0] != hub):
            raise OSError("Hub identity unavailable or changed")
        return hub, last[1] if last else 0

    def append(self, seat: BoardSeat, post: BoardPost) -> BoardRow:
        """Serialize retries, parent validation and ID allocation in one transaction."""
        with self._connection() as db:
            db.execute("BEGIN IMMEDIATE")
            hub, sequence = self._origin(db)
            previous = db.execute(
                "SELECT body FROM entries WHERE layout_id=? AND request_id=?",
                (seat.layout_id, post.request_id),
            ).fetchone()
            if previous:
                return seat.replay(previous[0], post)
            if (
                post.parent_id
                and not db.execute(
                    "SELECT 1 FROM entries WHERE layout_id=? AND room_id=? "
                    "AND entry_id=?",
                    (seat.layout_id, seat.room_id, post.parent_id),
                ).fetchone()
            ):
                raise BoardConflictError("parent unavailable in this Room")
            row = seat.issue(hub, sequence + 1, post)
            body = CanonicalRow.encode(row)
            db.execute(
                "INSERT INTO entries VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    row.sequence,
                    hub,
                    post.request_id,
                    row.entry_id,
                    seat.layout_id,
                    seat.room_id,
                    row.time_us,
                    body,
                ),
            )
            return BoardRow.model_validate_json(body)
