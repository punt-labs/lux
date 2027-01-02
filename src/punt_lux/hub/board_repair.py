"""Compare a pair of direct endpoints and verify repair in both directions."""

from __future__ import annotations

from dataclasses import dataclass
from heapq import merge
from itertools import groupby
from typing import TYPE_CHECKING, Protocol, final
from uuid import uuid4

from punt_lux.hub.room_board import BoardConflictError
from punt_lux.wire.mesh.inventory import InventoryScope, InventorySnapshot

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.hub.board_replica import RowTransfer
    from punt_lux.hub.board_snapshot import BoardCut
    from punt_lux.wire.mesh.inventory import InventoryEntry, InventoryPage


class RepairPort(Protocol):
    """The local endpoint or its authenticated direct-link proxy."""

    @property
    def layout(self) -> str: ...
    @property
    def origin(self) -> str: ...
    @property
    def peer(self) -> str: ...
    def cut(self) -> BoardCut: ...
    def rooms(self, origin: str, cut: BoardCut) -> Iterator[str]: ...
    def pages(
        self, scope: InventoryScope, cut: BoardCut
    ) -> Iterator[InventoryPage]: ...
    def export(self, scope: InventoryScope, sequence: int) -> RowTransfer: ...
    def ingest(self, transfer: RowTransfer) -> bool: ...
    def start(self) -> None: ...
    def disconnect(self) -> None: ...
    def complete(self) -> None: ...
    def conflict(self) -> None: ...
    def fence(self, scope: InventoryScope, sequence: int) -> None: ...


class BoardChangedError(RuntimeError):
    """Leave the link catching up until another round sees stable inventories."""


@final
@dataclass(frozen=True, slots=True)
class _Snapshot:
    port: RepairPort
    cut: BoardCut

    def entries(self, scope: InventoryScope) -> Iterator[InventoryEntry]:
        previous = 0
        done = False
        for index, page in enumerate(self.port.pages(scope, self.cut)):
            if done:
                raise ValueError("extra inventory page")
            page.check_position(scope, index, previous)
            yield from page.entries
            if page.entries:
                previous = page.entries[-1].sequence
            done = page.final
        if not done:
            raise ValueError("incomplete inventory")

    def rooms(self, origin: str) -> Iterator[str]:
        previous = ""
        for room in self.port.rooms(origin, self.cut):
            if room <= previous:
                raise ValueError("unordered Room inventory")
            previous = room
            yield room


@final
@dataclass(frozen=True, slots=True)
class _Direction:
    source: _Snapshot
    target: _Snapshot
    verify: bool

    def run(self, round_id: str) -> int:
        origin = self.source.port.origin
        rooms = merge(self.source.rooms(origin), self.target.rooms(origin))
        return sum(
            self._room(InventoryScope(self.source.port.layout, room, origin, round_id))
            for room, _ in groupby(rooms)
        )

    def _room(self, scope: InventoryScope) -> int:
        if self.verify:
            self._confirm(scope)
            return 0
        copies = self.target.entries(scope)
        copy = next(copies, None)
        count = 0
        for entry in self.source.entries(scope):
            if copy and copy.sequence < entry.sequence:
                self.source.port.fence(scope, copy.sequence)
                raise BoardConflictError("replica has no original")
            if copy and copy.sequence == entry.sequence:
                if copy.digest != entry.digest:
                    raise BoardConflictError("immutable digest conflict")
                copy = next(copies, None)
            else:
                count += self._send(scope, entry)
        if copy:
            self.source.port.fence(scope, copy.sequence)
            raise BoardConflictError("replica has no original")
        return count

    def _confirm(self, scope: InventoryScope) -> None:
        snapshot = InventorySnapshot.from_source(
            scope, lambda: self.target.entries(scope)
        )
        for delta in snapshot.compare(self.source.port.pages(scope, self.source.cut)):
            if delta.send:
                self.source.port.fence(scope, delta.send[0])
                raise BoardConflictError("replica has no original")
            raise BoardChangedError("new writes require another comparison")

    def _send(self, scope: InventoryScope, entry: InventoryEntry) -> int:
        transfer = self.source.port.export(scope, entry.sequence)
        if transfer.scope != scope or transfer.entry != entry:
            raise BoardConflictError("response differs from advertised entry")
        return int(self.target.port.ingest(transfer))


@final
@dataclass(frozen=True, slots=True)
class BoardRepair:
    """Run one bounded-memory round; the link invokes this on connect or change."""

    local: RepairPort
    remote: RepairPort

    def __post_init__(self) -> None:
        if (self.local.layout, self.local.origin, self.local.peer) != (
            self.remote.layout,
            self.remote.peer,
            self.remote.origin,
        ):
            raise ValueError("mismatched board session")

    def run(self) -> int:
        """Return committed deliveries only after a fresh stable two-way comparison."""
        try:
            self.local.start()
            self.remote.start()
            count = self._compare(verify=False)
            self._compare(verify=True)
            self.remote.complete()
            self.local.complete()
            return count
        except ValueError:
            self.local.conflict()
            self.remote.conflict()
            raise
        except OSError:
            self.local.disconnect()
            self.remote.disconnect()
            raise

    def _compare(self, *, verify: bool) -> int:
        left = _Snapshot(self.local, self.local.cut())
        right = _Snapshot(self.remote, self.remote.cut())
        round_id = uuid4().hex
        count = _Direction(left, right, verify).run(round_id)
        count += _Direction(right, left, verify).run(round_id)
        if verify and (self.local.cut() != left.cut or self.remote.cut() != right.cut):
            raise BoardChangedError("inventory changed during verification")
        return count
