"""Drive both live board callbacks through one-slot queues."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

from punt_lux.hub.board_sync import BoardSync
from punt_lux.hub.mesh.dispatch import MeshDispatch
from punt_lux.hub.room_board import RoomBoard
from punt_lux.wire.mesh.hello import RoomHello
from punt_lux.wire.operations.board import BoardPost
from tests.hub.test_board_replica import ALICE, BOB, FAILURE

if TYPE_CHECKING:
    from punt_lux.hub.mesh.link import RoomSession


class Loop:
    def __init__(
        self,
        own: str,
        peer: str,
        incoming: asyncio.Queue[bytes],
        outgoing: asyncio.Queue[bytes],
    ) -> None:
        self.peer = SimpleNamespace(instance_id=peer)
        self.local_hello = RoomHello("layout", "localhost", own, peer, 1, own * 2)
        self.hello = RoomHello("layout", "localhost", peer, own, 1, peer * 2)
        self.session_id = "nonce"
        self.incoming = incoming
        self.outgoing = outgoing

    def current(self) -> bool:
        return True

    async def send(self, data: bytes) -> None:
        assert 0 < len(data) <= 262143
        await self.outgoing.put(data)

    async def receive(self) -> bytes:
        return await self.incoming.get()


async def exchange(a: RoomBoard, b: RoomBoard) -> None:
    left: asyncio.Queue[bytes] = asyncio.Queue(1)
    right: asyncio.Queue[bytes] = asyncio.Queue(1)
    tasks = [
        asyncio.create_task(
            MeshDispatch(lambda _: {}, BoardSync(x))(
                cast("RoomSession", Loop(x.instance_id(), y.instance_id(), p, q))
            )
        )
        for x, y, p, q in ((a, b, left, right), (b, a, right, left))
    ]
    try:
        async with asyncio.timeout(20):
            while any(
                x.coverage.report("layout").status != "Connected" for x in (a, b)
            ):
                for task in tasks:
                    if task.done():
                        task.result()
                await asyncio.sleep(0.01)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def test_callback_pair(tmp_path: Path) -> None:
    a = RoomBoard(tmp_path / "a" / "board.db")
    b = RoomBoard(tmp_path / "b" / "board.db")
    first = a.append(ALICE, FAILURE)
    asyncio.run(exchange(a, b))
    assert b.read(BOB) == (first,)
    fix = b.append(
        BOB,
        BoardPost(
            request_id="fix",
            kind="proposed_fix",
            parent_id=first.entry_id,
            payload={"diff": "x" * 300000},
        ),
    )
    asyncio.run(exchange(a, b))
    assert a.read(ALICE) == (first, fix)
    assert a.coverage.report("layout").status.startswith("Disconnected")
