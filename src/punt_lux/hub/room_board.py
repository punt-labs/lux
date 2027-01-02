"""Store immutable local Room rows independently of Display and session lifetime."""

from __future__ import annotations

import re
import sqlite3
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, final

import rfc8785

from punt_lux.hub.board_coverage import BoardRoster
from punt_lux.hub.hub_instance import HubInstance
from punt_lux.hub.private_database import PrivateDatabase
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

    def issue(
        self, hub_id: str, sequence: int, post: BoardPost, *, floor_us: int = 0
    ) -> BoardRow:
        """Assign the immutable, lexically sortable Hub and sequence pair."""
        return BoardRow(
            layout_id=self.layout_id,
            room_id=self.room_id,
            author=self.author,
            hub_id=hub_id,
            sequence=sequence,
            time_us=max(floor_us, time.time_ns() // 1000),
            entry_id=f"{hub_id}:{sequence:019d}",
            post=post,
        )


@final
@dataclass(frozen=True, slots=True)
class BoardPage:
    """One client read, bounded by row count and total canonical bytes."""

    rows: tuple[BoardRow, ...]
    next_after: str | None = None

    @classmethod
    def collect(cls, cursor: sqlite3.Cursor, seen: int = 0) -> BoardPage:
        """Return a continuation only if another row exists."""
        rows: list[BoardRow] = []
        remaining = 4 * 1024 * 1024
        for (body,) in cursor:
            if len(body) > 4 * 1024 * 1024:
                raise ValueError("incompatible stored row")
            if len(rows) == 128 or len(body) > remaining:
                return cls(tuple(rows), f"{rows[-1].entry_id}/{seen + len(rows)}")
            rows.append(BoardRow.model_validate_json(body))
            remaining -= len(body)
        return cls(tuple(rows))


@final
@dataclass(frozen=True, slots=True)
class RoomBoard:
    """Commit each row and its sequence together before acknowledging it."""

    path: Path

    @property
    def coverage(self) -> BoardRoster:
        """Return the board's per-layout roster and coverage report."""
        return BoardRoster(self)

    @contextmanager
    def connection(self) -> Generator[sqlite3.Connection]:
        """Open the local and replica tables in one durable transaction domain."""
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(PrivateDatabase.connect(self.path)) as db, db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("""CREATE TABLE IF NOT EXISTS coverage (
                layout TEXT NOT NULL, peer TEXT NOT NULL, boot TEXT, token TEXT,
                state TEXT, conflict INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(layout,peer))""")
            db.execute("""CREATE TABLE IF NOT EXISTS origin_fault (
                hub_id TEXT PRIMARY KEY NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS entries (
                sequence INTEGER PRIMARY KEY, hub_id TEXT NOT NULL,
                request_id TEXT NOT NULL, entry_id TEXT UNIQUE NOT NULL,
                layout_id TEXT NOT NULL, room_id TEXT NOT NULL,
                time_us INTEGER NOT NULL, body BLOB NOT NULL,
                UNIQUE(layout_id, request_id)
            )""")
            db.execute("""CREATE INDEX IF NOT EXISTS presentation
                ON entries(layout_id, room_id, time_us, entry_id)""")
            db.execute("""CREATE TABLE IF NOT EXISTS replicas (
                arrival INTEGER PRIMARY KEY,
                sequence INTEGER NOT NULL, hub_id TEXT NOT NULL,
                entry_id TEXT NOT NULL, layout_id TEXT NOT NULL,
                room_id TEXT NOT NULL, time_us INTEGER NOT NULL, body BLOB NOT NULL,
                UNIQUE(layout_id, hub_id, sequence), UNIQUE(layout_id, entry_id)
            )""")
            db.execute("""CREATE INDEX IF NOT EXISTS replica_presentation
                ON replicas(layout_id, room_id, time_us, entry_id)""")
            db.execute("""CREATE INDEX IF NOT EXISTS original_inventory
                ON entries(layout_id, hub_id, room_id, sequence)""")
            db.execute("""CREATE INDEX IF NOT EXISTS replica_inventory
                ON replicas(layout_id, hub_id, room_id, sequence)""")
            db.execute("""CREATE TEMP VIEW history AS
                SELECT layout_id, room_id, entry_id, time_us, body, hub_id, sequence,
                       'entries' AS source, sequence AS position FROM entries
                UNION ALL
                SELECT layout_id, room_id, entry_id, time_us, body, hub_id, sequence,
                       'replicas', arrival FROM replicas""")
            yield db

    def read(self, seat: BoardSeat) -> tuple[BoardRow, ...]:
        """Return the first page of the current Room's history."""
        return self.page(seat).rows

    def page(self, seat: BoardSeat, after: str | None = None) -> BoardPage:
        """Resolve a cursor only inside the writer's current layout and Room."""
        with self.connection() as db:
            db.execute("BEGIN")
            last, entry, seen = self._cursor(db, seat, after)
            return BoardPage.collect(
                db.execute(
                    "SELECT body FROM history WHERE layout_id=? AND room_id=? "
                    "AND (time_us,entry_id) > (?,?) "
                    "ORDER BY time_us,entry_id LIMIT 129",
                    (seat.layout_id, seat.room_id, last, entry),
                ),
                seen,
            )

    @staticmethod
    def _cursor(
        db: sqlite3.Connection, seat: BoardSeat, after: str | None
    ) -> tuple[int, str, int]:
        if after is None:
            return -1, "", 0
        entry, marker, count = after.partition("/")
        room = (seat.layout_id, seat.room_id)
        found = db.execute(
            "SELECT time_us FROM history WHERE layout_id=? "
            "AND room_id=? AND entry_id=?",
            (*room, entry),
        ).fetchone()
        if not found:
            raise InvalidBoardRowError("unknown board cursor")
        # Rows are immutable and never deleted. A growing prefix means repair
        # inserted history behind this reader. A bare ID remains a seek key.
        seen = db.execute(
            "SELECT count(*) FROM history WHERE layout_id=? AND room_id=? "
            "AND (time_us,entry_id) <= (?,?)",
            (*room, found[0], entry),
        ).fetchone()[0]
        if marker and count != str(seen):
            raise BoardConflictError(
                "earlier board entries arrived; restart pagination"
            )
        return found[0], entry, seen

    def instance_id(self) -> str:
        """Resolve the persistent local identity even before the first append."""
        hub = HubInstance(self.path.parent).instance_id()
        if not re.fullmatch("[0-9a-f]{32}", hub):
            raise OSError("Hub identity unavailable")
        return hub

    def _origin(self, db: sqlite3.Connection) -> tuple[str, int]:
        hub = self.instance_id()
        if db.execute("SELECT 1 FROM origin_fault WHERE hub_id=?", (hub,)).fetchone():
            raise BoardConflictError("missing history; restore the original store")
        last = db.execute(
            "SELECT hub_id, sequence FROM entries ORDER BY sequence DESC LIMIT 1"
        ).fetchone()
        if not hub or (last and last[0] != hub):
            raise OSError("Hub identity unavailable or changed")
        return hub, last[1] if last else 0

    @staticmethod
    def _floor(db: sqlite3.Connection, seat: BoardSeat) -> int:
        # Local ties use the padded sequence. A peer can sort after us at
        # equal time, so advance past its last timestamp in this Room only.
        local, peer = db.execute(
            "SELECT (SELECT max(time_us) FROM entries "
            "WHERE layout_id=?1 AND room_id=?2), "
            "(SELECT max(time_us) FROM replicas "
            "WHERE layout_id=?1 AND room_id=?2)",
            (seat.layout_id, seat.room_id),
        ).fetchone()
        peer_floor = 0 if peer is None else min(int(peer) + 1, 2**53 - 1)
        return max(int(local or 0), peer_floor)

    def append(self, seat: BoardSeat, post: BoardPost) -> BoardRow:
        """Serialize retries, parent validation and ID allocation in one transaction."""
        with self.connection() as db:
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
                    "SELECT 1 FROM history WHERE layout_id=? AND room_id=? "
                    "AND entry_id=?",
                    (seat.layout_id, seat.room_id, post.parent_id),
                ).fetchone()
            ):
                raise BoardConflictError("parent unavailable in this Room")
            row = seat.issue(hub, sequence + 1, post, floor_us=self._floor(db, seat))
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
