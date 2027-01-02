"""Exchange Room inventories over the authenticated dispatcher's board channel."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from contextlib import nullcontext
from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from punt_lux.hub.board_replica import BoardReplica, RowTransfer
from punt_lux.hub.board_snapshot import BoardEndpoint
from punt_lux.hub.room_board import BoardConflictError
from punt_lux.wire.mesh.inventory import InventoryPage, InventoryScope

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.hub.board_snapshot import BoardCut
    from punt_lux.hub.mesh.dispatch import BoardLink
    from punt_lux.hub.room_board import RoomBoard
    from punt_lux.wire.mesh.inventory import InventoryEntry

_CHUNK = 64 * 1024
_MAX_ROW = 4 * 1024 * 1024


@final
@dataclass(frozen=True, slots=True)
class _Chunk:
    raw: bytes

    def size(self) -> int:
        if not self.raw.startswith(b"D") or not 9 < len(self.raw) <= 9 + _CHUNK:
            raise ValueError("invalid board frame")
        size = int.from_bytes(self.raw[1:5])
        if not 0 < size <= _MAX_ROW:
            raise ValueError("invalid row size")
        return size

    def append(self, data: bytearray, total: int) -> int:
        size = self.size()
        if (
            total not in (0, size)
            or int.from_bytes(self.raw[5:9]) != len(data)
            or len(data) + len(self.raw) - 9 > size
        ):
            raise ValueError("invalid row chunk")
        data.extend(self.raw[9:])
        return size


@final
@dataclass(frozen=True, slots=True)
class BoardSync:
    """Pass this callable as the board handler of MeshDispatch."""

    store: RoomBoard

    def expected_layouts(self) -> tuple[str, ...]:
        """Identify saved coverage even when no consent remains on disk."""
        try:
            return self.store.coverage.layouts()
        except sqlite3.Error as exc:
            raise OSError("could not read expected Room peers") from exc

    def expected_peers(self, layout: str) -> tuple[str, ...]:
        """Read disconnected peer IDs without creating a board or granting access."""
        if not self.store.path.exists():
            return ()
        try:
            return tuple(
                peer.peer_id for peer in self.store.coverage.report(layout).peers
            )
        except sqlite3.Error as exc:
            raise OSError("could not read expected Room peers") from exc

    def expect(self, layout: str, peers: tuple[str, ...]) -> None:
        """Persist expected coverage before claiming a layout is synchronized."""
        try:
            self.store.coverage.expect(layout, peers)
        except sqlite3.Error as exc:
            raise OSError("could not record expected Room peers") from exc

    async def __call__(self, link: BoardLink) -> None:
        """Compare on admission, on either writer changing and periodically."""
        session = link.session
        local, remote = session.local_hello, session.hello
        if (
            local.layout_id != remote.layout_id
            or remote.instance_id != session.peer.instance_id
            or local.instance_id != self.store.instance_id()
        ):
            raise ConnectionError("unexpected board session")

        def hold() -> nullcontext[None]:
            if not link.current():
                raise ConnectionError("retired board link")
            return nullcontext()

        replica = BoardReplica(
            self.store, local.layout_id, remote.instance_id, hold, session.commit_lock
        )
        endpoint = BoardEndpoint(replica)
        exchange = _Stream(link, endpoint)
        try:
            await exchange.run()
        except ValueError:
            await asyncio.to_thread(endpoint.conflict)
            raise
        finally:
            link.stop_board_stream()
            await asyncio.to_thread(endpoint.disconnect)


@final
@dataclass(frozen=True, slots=True)
class _Stream:
    link: BoardLink
    end: BoardEndpoint

    async def _receive(self) -> bytes:
        async with asyncio.timeout(60):
            return await self.link.receive()

    async def _both(self, *, ready: bool) -> bool:
        await self.link.send(b"yes" if ready else b"no")
        reply = await self._receive()
        if reply not in (b"yes", b"no"):
            raise ValueError("expected board comparison result")
        return ready and reply == b"yes"

    async def run(self) -> None:
        previous = None
        turn = 0
        while self.link.current():
            cut = await asyncio.to_thread(self.end.cut)
            if not await self._both(ready=turn % 30 != 0 and previous == cut):
                await asyncio.to_thread(self.end.start)
                previous = await self._repair(turn)
                await asyncio.to_thread(self.end.complete)
            turn += 1
            await asyncio.sleep(1)

    async def _repair(self, turn: int) -> BoardCut:
        attempt = 0
        while True:
            pin = await asyncio.to_thread(self.end.cut)
            round_id = f"{self.link.session.session_id}:{turn}:{attempt}"
            for origin in sorted((self.end.origin, self.end.peer)):
                if origin == self.end.origin:
                    await self._publish(pin, round_id)
                else:
                    await self._consume(pin, round_id)
            current = await asyncio.to_thread(self.end.cut)
            if await self._both(ready=current == pin):
                return current
            attempt += 1

    async def _publish(self, pin: BoardCut, round_id: str) -> None:
        rooms = self.end.rooms(self.end.origin, pin)
        while (room := await asyncio.to_thread(next, rooms, None)) is not None:
            scope = InventoryScope(self.end.layout, room, self.end.origin, round_id)
            pages = self.end.pages(scope, pin)
            while (page := await asyncio.to_thread(next, pages, None)) is not None:
                await self.link.send(b"P" + json.dumps(page.to_dict()).encode())
                await self._requests(page)
        await self.link.send(b"end")
        if await self._ack(round_id) != b"ok":
            raise ValueError("missing board acknowledgement")

    async def _requests(self, page: InventoryPage) -> None:
        offers = {entry.sequence: entry for entry in page.entries}
        while True:
            command = await self._ack(page.scope.round_id)
            if command == b"ok":
                return
            sequence = self._requested(command)
            if sequence not in offers:
                raise ValueError("unadvertised board request")
            transfer = await asyncio.to_thread(self.end.export, page.scope, sequence)
            if transfer.entry != offers.pop(sequence):
                raise BoardConflictError("original changed after inventory")
            await self._send(transfer.body)

    @staticmethod
    def _requested(command: bytes) -> int:
        if len(command) != 9 or not command.startswith(b"?"):
            raise ValueError("unexpected board request")
        return int.from_bytes(command[1:])

    async def _send(self, data: bytes) -> None:
        for offset in range(0, len(data), _CHUNK):
            header = len(data).to_bytes(4) + offset.to_bytes(4)
            await self.link.send(b"D" + header + data[offset : offset + _CHUNK])

    async def _ack(self, round_id: str) -> bytes:
        reply = await self._receive()
        if reply.startswith(b"L"):
            room = reply[9:].decode()
            scope = InventoryScope(self.end.layout, room, self.end.origin, round_id)
            self.end.fence(scope, int.from_bytes(reply[1:9]))
            raise BoardConflictError("replica without original")
        if reply != b"ok" and not reply.startswith(b"?"):
            raise ValueError("board comparison refused")
        return reply

    async def _consume(self, pin: BoardCut, round_id: str) -> None:
        rooms = self.end.rooms(self.end.peer, pin)
        known = await asyncio.to_thread(next, rooms, None)
        last = ""
        while (data := await self._receive()) != b"end":
            page = self._page(data)
            room = page.scope.room_id
            if room <= last:
                raise ValueError("unordered board Rooms")
            if known and known < room:
                await self._lost_room(known, pin, round_id)
            if known == room:
                known = await asyncio.to_thread(next, rooms, None)
            scope = InventoryScope(self.end.layout, room, self.end.peer, round_id)
            await self._room(scope, pin, page)
            last = room
        if known:
            await self._lost_room(known, pin, round_id)
        await self.link.send(b"ok")

    @staticmethod
    def _page(data: bytes) -> InventoryPage:
        if not data.startswith(b"P"):
            raise ValueError("expected inventory page")
        return InventoryPage.from_dict(json.loads(data[1:]))

    def _copies(self, scope: InventoryScope, pin: BoardCut) -> Iterator[InventoryEntry]:
        for page in self.end.pages(scope, pin):
            yield from page.entries

    async def _lost_room(self, room: str, pin: BoardCut, round_id: str) -> None:
        scope = InventoryScope(self.end.layout, room, self.end.peer, round_id)
        entry = await asyncio.to_thread(next, self._copies(scope, pin), None)
        if entry is None:
            raise BoardConflictError("missing replica evidence")
        await self._lost(room, entry.sequence)

    async def _lost(self, room: str, sequence: int) -> None:
        await self.link.send(b"L" + sequence.to_bytes(8) + room.encode())
        raise BoardConflictError("missing original")

    async def _room(
        self, scope: InventoryScope, pin: BoardCut, page: InventoryPage
    ) -> None:
        copies = self._copies(scope, pin)
        held = await asyncio.to_thread(next, copies, None)
        index = previous = 0
        while True:
            page.check_position(scope, index, previous)
            for entry in page.entries:
                previous = entry.sequence
                if await self._matched(scope, entry, held):
                    held = await asyncio.to_thread(next, copies, None)
                else:
                    await self._fetch(scope, entry)
            if page.final and held:
                await self._lost(scope.room_id, held.sequence)
            await self.link.send(b"ok")
            if page.final:
                return
            index += 1
            page = self._page(await self._receive())

    async def _matched(
        self, scope: InventoryScope, entry: InventoryEntry, held: InventoryEntry | None
    ) -> bool:
        if held is None or held.sequence > entry.sequence:
            return False
        if held.sequence < entry.sequence:
            await self._lost(scope.room_id, held.sequence)
        if held != entry:
            raise BoardConflictError("conflicting board digest")
        return True

    async def _fetch(self, scope: InventoryScope, entry: InventoryEntry) -> None:
        await self.link.send(b"?" + entry.sequence.to_bytes(8))
        data = bytearray()
        total = 0
        while not total or len(data) < total:
            total = _Chunk(await self._receive()).append(data, total)
        await asyncio.to_thread(self.end.ingest, RowTransfer(scope, entry, bytes(data)))
