"""An application failure must retire only its current session."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from punt_lux.hub.mesh.link import RoomMesh, RoomSession
from punt_lux.trust import CertificateAuthority
from tests.hub.mesh.link.test_mesh import _node


@pytest.mark.integration
def test_handler_error_reconnects(tmp_path: Path) -> None:
    ca = CertificateAuthority.create()
    (tmp_path / "ca").write_bytes(ca.certificate_pem())
    a, client = _node(tmp_path, ca, "a")
    b, server = _node(tmp_path, ca, "b")
    attempts: asyncio.Queue[RoomSession] = asyncio.Queue()
    failed = asyncio.Event()

    async def handler(session: RoomSession) -> None:
        if session.outbound:
            attempts.put_nowait(session)
            if not failed.is_set():
                failed.set()
                raise RuntimeError("application failed")
        await session.receive()

    async def run() -> None:
        left = RoomMesh(a, client, handler)
        right = RoomMesh(b, server, handler)
        try:
            right.update("layout", 1, [a, b])
            left.update("layout", 1, [a, b])
            old, fresh = await attempts.get(), await attempts.get()
            assert not old.current() and fresh.current()
            assert old.session_id != fresh.session_id
        finally:
            await asyncio.gather(left.close(), right.close())

    asyncio.run(asyncio.wait_for(run(), 5))
