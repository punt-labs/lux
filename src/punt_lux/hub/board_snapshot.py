"""Serve ordered inventories without holding SQLite locks across the link."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Self, final
from uuid import uuid4

from punt_lux.hub.board_coverage import BoardSession
from punt_lux.hub.room_board import BoardConflictError, CanonicalRow
from punt_lux.wire.mesh.inventory import PAGE_SIZE, InventoryEntry, InventorySnapshot
from punt_lux.wire.operations.board import BoardRow

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.hub.board_replica import BoardReplica, RowTransfer
    from punt_lux.wire.mesh.inventory import InventoryPage, InventoryScope


@final
@dataclass(frozen=True, slots=True)
class BoardCut:
    """Capture the insertion boundaries, including out-of-order replica arrivals."""

    originals: int
    replicas: int

    @classmethod
    def from_replica(cls, link: BoardReplica) -> Self:
        """Pin both sides of this endpoint in a single SQLite statement."""
        with link.hold(), link.board.connection() as db:
            own, copies = db.execute(
                "SELECT (SELECT max(sequence) FROM entries WHERE layout_id=?), "
                "(SELECT max(rowid) FROM replicas WHERE layout_id=? AND hub_id=?)",
                (link.layout_id, link.layout_id, link.peer_id),
            ).fetchone()
            return cls(own or 0, copies or 0)


@final
@dataclass(frozen=True, slots=True)
class BoardEndpoint:
    """Expose this store's originals and only the bound peer's replica inventory."""

    link: BoardReplica
    _token: str = field(default_factory=lambda: uuid4().hex, init=False)

    @property
    def _session(self) -> BoardSession:
        return BoardSession(self.link.board, self.layout, self.peer, self._token)

    def start(self) -> None:
        """Enter catch-up under the authenticated link's current generation."""
        with self.link.hold():
            self._session.start()

    def disconnect(self) -> None:
        """Mark this session offline without touching a successor."""
        # A cancelled worker may still be inside SQLite. Drain only an already
        # admitted commit, releasing the lock before any new database work.
        with self.link.commit_lock:
            pass
        self._session.mark("Disconnected — updates may be missing")

    def complete(self) -> None:
        """Publish a verified round only while the binding is still current."""
        with self.link.hold():
            self._session.mark("Connected")

    def conflict(self) -> None:
        """Expose conflicting evidence until a successful recheck."""
        self._session.mark("Catching up", conflict=True)

    def fence(self, scope: InventoryScope, sequence: int) -> None:
        """Stop local sequence allocation after a replica proves origin loss."""
        self.link.require(scope, self.origin)
        with self.link.hold(), self.link.board.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute(
                "SELECT room_id FROM entries WHERE layout_id=? AND hub_id=? "
                "AND sequence=?",
                (self.layout, self.origin, sequence),
            ).fetchone()
            if current:
                if current[0] != scope.room_id:
                    raise BoardConflictError("entry ID belongs to another Room")
                return
            db.execute("INSERT OR IGNORE INTO origin_fault VALUES (?)", (self.origin,))

    @property
    def origin(self) -> str:
        """Return the persistent identity bound to the local store."""
        return self.link.local_id

    @property
    def layout(self) -> str:
        """Return this authenticated session's layout."""
        return self.link.layout_id

    @property
    def peer(self) -> str:
        """Return the expected remote store."""
        return self.link.peer_id

    def cut(self) -> BoardCut:
        """Sample the visible insertions before streaming a comparison round."""
        return BoardCut.from_replica(self.link)

    def _source(self, origin: str, cut: BoardCut) -> tuple[str, int]:
        if origin == self.origin:
            return "entries", cut.originals
        if origin == self.peer:
            return "replicas", cut.replicas
        raise ValueError("unrelated origin")

    def rooms(self, origin: str, cut: BoardCut) -> Iterator[str]:
        """Include replica-only Rooms so missing originals cannot escape detection."""
        table, bound = self._source(origin, cut)
        after = ""
        while True:
            with self.link.hold(), self.link.board.connection() as db:
                batch = db.execute(
                    "SELECT DISTINCT room_id FROM history WHERE layout_id=? "
                    "AND hub_id=? AND source=? AND position<=? AND room_id>? "
                    "ORDER BY room_id LIMIT ?",
                    (self.layout, origin, table, bound, after, PAGE_SIZE),
                ).fetchall()
            if not batch:
                return
            for (room,) in batch:
                after = room
                yield room

    def _entries(
        self, scope: InventoryScope, cut: BoardCut
    ) -> Iterator[InventoryEntry]:
        table, bound = self._source(scope.origin, cut)
        after = 0
        while True:
            with self.link.hold(), self.link.board.connection() as db:
                rows = db.execute(
                    "SELECT sequence, body FROM history WHERE layout_id=? "
                    "AND room_id=? AND hub_id=? AND source=? "
                    "AND position<=? AND sequence>? "
                    "ORDER BY sequence LIMIT ?",
                    (
                        self.layout,
                        scope.room_id,
                        scope.origin,
                        table,
                        bound,
                        after,
                        PAGE_SIZE,
                    ),
                )
                # Hash one body at a time. Only bounded digest metadata leaves SQLite.
                batch = tuple(self._entry(scope, n, body) for n, body in rows)
            if not batch:
                return
            yield from batch
            after = batch[-1].sequence

    @staticmethod
    def _entry(scope: InventoryScope, sequence: int, body: bytes) -> InventoryEntry:
        row = BoardRow.model_validate_json(body)
        if (row.layout_id, row.room_id, row.hub_id, row.sequence) != (
            scope.layout_id,
            scope.room_id,
            scope.origin,
            sequence,
        ) or CanonicalRow.encode(row) != body:
            raise BoardConflictError("stored row disagrees with inventory")
        return InventoryEntry.from_row(sequence, row.model_dump())

    def pages(self, scope: InventoryScope, cut: BoardCut) -> Iterator[InventoryPage]:
        """Stream repeatable bounded pages in ascending sequence order."""
        self.link.require(scope, scope.origin)
        return InventorySnapshot.from_source(
            scope, lambda: self._entries(scope, cut)
        ).pages()

    def export(self, scope: InventoryScope, sequence: int) -> RowTransfer:
        """Read one original in response to a missing inventory entry."""
        return self.link.export(scope, sequence)

    def ingest(self, transfer: RowTransfer) -> bool:
        """Commit a verified transfer before returning its acknowledgement."""
        return self.link.ingest(transfer)
