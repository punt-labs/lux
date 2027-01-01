"""A live control change invalidates both current and pending mesh work."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal

import pytest

from punt_lux.hub.board_sync import BoardSync
from punt_lux.hub.mesh.dispatch import MeshDispatch
from punt_lux.hub.mesh.link import Peer, RoomMesh, RoomSession
from punt_lux.hub.mesh.link.runtime import RoomRuntime
from punt_lux.hub.room_board import RoomBoard
from punt_lux.trust import CertificateAuthority
from tests.hub.mesh.link.test_mesh import _node


@dataclass(frozen=True)
class Choice:
    peer: Peer
    generation: int
    action: Literal["join", "withdraw"] = "join"
    layout_id: str = "layout"


@dataclass
class Source:
    choice: Choice
    peers: tuple[Peer, ...]
    layout_id: str = "layout"
    revision: int = 1

    def current(self, layout_id: str) -> Source | None:
        return (
            self
            if self.choice.action == "join" and layout_id == self.layout_id
            else None
        )


def test_offline_introductions_count_until_removed(tmp_path: Path) -> None:
    ca = CertificateAuthority.create()
    (tmp_path / "ca").write_bytes(ca.certificate_pem())
    board = RoomBoard(tmp_path / "board.db")
    peer, client = _node(tmp_path, ca, "a")
    local = replace(peer, instance_id=board.instance_id())
    offline, _ = _node(tmp_path, ca, "b")
    source = Source(Choice(local, 1), (local, offline))

    async def run() -> None:
        owner = RoomRuntime(source, client, MeshDispatch(board=BoardSync(board)))
        try:
            await owner._refresh()
            report = board.coverage.report("layout")
            assert report.status == "Disconnected — updates may be missing"
            assert [p.peer_id for p in report.peers] == [offline.instance_id]
            assert board.coverage.report("unrelated").status == "local-only"
            source.peers = (local,)
            source.revision += 1
            await owner._refresh()
            assert board.coverage.report("layout").status == "local-only"
        finally:
            await owner.suspend()

    asyncio.run(run())


@pytest.mark.integration
def test_live_choice(tmp_path: Path) -> None:
    ca = CertificateAuthority.create()
    (tmp_path / "ca").write_bytes(ca.certificate_pem())
    a, client = _node(tmp_path, ca, "a")
    b, server = _node(tmp_path, ca, "b")
    source = Source(Choice(a, 1), (a, b))
    sessions: asyncio.Queue[RoomSession] = asyncio.Queue()

    async def handle(session: RoomSession) -> None:
        if session.outbound:
            sessions.put_nowait(session)
        await session.receive()

    async def run() -> None:
        owner = RoomRuntime(source, client, handle)
        right = RoomMesh(b, server, handle)
        right.update("layout", 1, (a, b))
        task = asyncio.create_task(owner.run())
        try:
            old = await sessions.get()
            await owner.changed()
            assert old.current(), "repeated enablement interrupted the live session"
            source.choice = Choice(a, 2, "withdraw")
            await owner.changed()
            assert not old.current()
            with pytest.raises(ConnectionError):
                await old.send(b"late")
            source.choice = Choice(a, 3)
            await owner.changed()
            new = await sessions.get()
            assert old.session_id != new.session_id
            source.peers = (a,)
            source.revision += 1
            with pytest.raises(ConnectionError):
                await asyncio.wait_for(new.receive(), 3)
            assert not new.current()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await right.close()

    asyncio.run(asyncio.wait_for(run(), 10))
