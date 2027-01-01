"""An application failure must retire only its current session."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from punt_lux.hub.mesh.link import RoomMesh, RoomSession
from punt_lux.trust import CertificateAuthority
from punt_lux.wire.mesh.framing import RoomFrame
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


@pytest.mark.integration
def test_payload_limit(tmp_path: Path) -> None:
    ca = CertificateAuthority.create()
    (tmp_path / "ca").write_bytes(ca.certificate_pem())
    a, client = _node(tmp_path, ca, "a")
    b, server = _node(tmp_path, ca, "b")
    sessions: asyncio.Queue[RoomSession] = asyncio.Queue()

    async def hold(session: RoomSession) -> None:
        sessions.put_nowait(session)
        await asyncio.Event().wait()

    async def run() -> None:
        left = RoomMesh(a, client, hold)
        right = RoomMesh(b, server, hold)
        try:
            right.update("layout", 1, [a, b])
            left.update("layout", 1, [a, b])
            first, second = await sessions.get(), await sessions.get()
            with pytest.raises(ValueError, match="application message"):
                await first.send(bytes(RoomFrame.LIMIT))
            payload = bytes(RoomFrame.LIMIT - 1)
            await first.send(payload)
            assert await second.receive() == payload
        finally:
            await asyncio.gather(left.close(), right.close())

    asyncio.run(asyncio.wait_for(run(), 10))
