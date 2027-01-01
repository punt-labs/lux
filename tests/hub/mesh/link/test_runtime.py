"""A live control change invalidates both current and pending mesh work."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import pytest

from punt_lux.hub.mesh.link import Peer, RoomMesh, RoomSession
from punt_lux.hub.mesh.link.runtime import RoomRuntime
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
