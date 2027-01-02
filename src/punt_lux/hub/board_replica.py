"""Transfer verified rows only between an origin and its direct replica."""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.room_board import BoardConflictError, CanonicalRow
from punt_lux.wire.mesh.inventory import InventoryEntry, InventoryScope
from punt_lux.wire.operations.board import BoardRow

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Callable
    from contextlib import AbstractContextManager

    from punt_lux.hub.room_board import RoomBoard


@final
@dataclass(frozen=True, slots=True)
class RowTransfer:
    """A single reassembled immutable row with its advertised inventory digest."""

    scope: InventoryScope
    entry: InventoryEntry
    body: bytes

    @classmethod
    def from_row(cls, scope: InventoryScope, row: BoardRow) -> Self:
        """Bind a canonical body to the inventory identity."""
        entry = InventoryEntry.from_row(row.sequence, row.model_dump())
        return cls(scope, entry, CanonicalRow.encode(row))

    def verified(self) -> BoardRow:
        """Reject noncanonical input, misdirected rows and conflicting digests."""
        if len(self.body) > 4 * 1024 * 1024:
            raise ValueError("oversized Room entry")
        row = BoardRow.model_validate_json(self.body)
        if (row.layout_id, row.room_id, row.hub_id) != (
            self.scope.layout_id,
            self.scope.room_id,
            self.scope.origin,
        ) or self != self.from_row(self.scope, row):
            raise BoardConflictError("entry scope or digest mismatch")
        return row


@final
@dataclass(frozen=True, slots=True)
class BoardReplica:
    """Bind one store to an authenticated peer and its session generation.

    Recheck the session after SQLite writer contention. Disconnect drains
    admitted commits under the same lock without blocking retirement.
    """

    board: RoomBoard
    layout_id: str
    peer_id: str
    hold: Callable[[], AbstractContextManager[object]]
    commit_lock: threading.Lock = field(
        default_factory=threading.Lock, repr=False, compare=False
    )
    _local: str = field(init=False)

    def __post_init__(self) -> None:
        if not self.layout_id.strip() or not re.fullmatch("[0-9a-f]{32}", self.peer_id):
            raise ValueError("invalid peer binding")
        object.__setattr__(self, "_local", self.board.instance_id())
        if self.peer_id == self._local:
            raise ValueError("cannot replicate to self")

    @property
    def local_id(self) -> str:
        """Refuse to continue an authenticated session across an identity change."""
        if self.board.instance_id() != self._local:
            raise ConnectionError("board origin changed")
        return self._local

    def require(self, scope: InventoryScope, origin: str) -> None:
        """Refuse another layout or an indirect source before accessing rows."""
        if (
            origin not in (self.local_id, self.peer_id)
            or scope.layout_id != self.layout_id
            or scope.origin != origin
        ):
            raise ValueError("unbound board origin or layout")

    def export(self, scope: InventoryScope, sequence: int) -> RowTransfer:
        """Return only a local original, never another Hub's replica."""
        self.require(scope, self.local_id)
        with self.hold(), self.board.connection() as db:
            found = db.execute(
                "SELECT body FROM entries WHERE layout_id=? AND room_id=? "
                "AND hub_id=? AND sequence=?",
                (scope.layout_id, scope.room_id, scope.origin, sequence),
            ).fetchone()
            if not found:
                raise BoardConflictError("missing original")
            body = bytes(found[0])
            row = BoardRow.model_validate_json(body)
            transfer = RowTransfer.from_row(scope, row)
            if transfer.body != body or transfer.entry.sequence != sequence:
                raise BoardConflictError("incompatible original")
            transfer.verified()
            return transfer

    def commit(self, db: sqlite3.Connection) -> None:
        """Admit a row or coverage change only while this link is current."""
        with self.commit_lock, self.hold():
            db.commit()

    def ingest(self, transfer: RowTransfer) -> bool:
        """Acknowledge after commit; an identical redelivery returns False."""
        self.require(transfer.scope, self.peer_id)
        row = transfer.verified()
        with self.board.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute(
                "SELECT body FROM replicas WHERE layout_id=? AND entry_id=?",
                (self.layout_id, row.entry_id),
            ).fetchone()
            if prior:
                if prior[0] != transfer.body:
                    raise BoardConflictError("conflicting replica across Rooms")
                with self.hold():
                    return False
            db.execute(
                "INSERT INTO replicas(sequence,hub_id,entry_id,layout_id,room_id,"
                "time_us,body) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    row.sequence,
                    row.hub_id,
                    row.entry_id,
                    row.layout_id,
                    row.room_id,
                    row.time_us,
                    transfer.body,
                ),
            )
            self.commit(db)
            return True
