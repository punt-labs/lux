"""Real TLS multiplexing, placement notifications and cancellation."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from punt_lux.hub.mesh.dispatch import BoardLink, MeshDispatch, ReadLink
from punt_lux.hub.mesh.link import RoomMesh
from punt_lux.trust import CertificateAuthority
from tests.hub.mesh.link.test_mesh import _node


@pytest.mark.integration
def test_dispatch(tmp_path: Path) -> None:
    ca = CertificateAuthority.create()
    (tmp_path / "ca").write_bytes(ca.certificate_pem())
    a, client = _node(tmp_path, ca, "a")
    b, server = _node(tmp_path, ca, "b")
    placements = {"lifetime": "room"}
    received: asyncio.Queue[tuple[BoardLink, bytes]] = asyncio.Queue()

    async def board(link: BoardLink) -> None:
        await link.send(link.session.local.instance_id.encode())
        received.put_nowait((link, await link.receive()))
        await link.receive()

    async def run() -> None:
        source = MeshDispatch(lambda _: placements, board)
        sink = MeshDispatch(lambda _: {}, board)
        left = RoomMesh(a, client, source)
        right = RoomMesh(b, server, sink)
        right.update("layout", 1, [a, b])
        left.update("layout", 1, [a, b])
        try:
            links = []
            for _ in range(2):
                link, body = await received.get()
                assert link.current() and body == link.session.peer.instance_id.encode()
                links.append(link)
            for place in ("room", "second", ""):
                if place:
                    placements["lifetime"] = place
                else:
                    placements.clear()
                source.changed("layout")
                while sink.members("layout", a.instance_id) != placements:
                    await asyncio.sleep(0.01)
        finally:
            await asyncio.gather(left.close(), right.close())
        for link in links:
            assert not link.current()
            with pytest.raises(ConnectionError):
                await link.send(b"late")
        assert sink.members("layout", a.instance_id) == {}

    asyncio.run(asyncio.wait_for(run(), 10))


@pytest.mark.integration
@pytest.mark.parametrize("failure", [TimeoutError, BlockingIOError])
def test_read_failure_keeps_board_and_presence(
    tmp_path: Path, failure: type[OSError]
) -> None:
    ca = CertificateAuthority.create()
    (tmp_path / "ca").write_bytes(ca.certificate_pem())
    a, client = _node(tmp_path, ca, "a")
    b, server = _node(tmp_path, ca, "b")
    boards: dict[str, BoardLink] = {}
    reads: dict[str, ReadLink] = {}
    placements = {"person": "room"}

    async def board(link: BoardLink) -> None:
        boards[link.session.local.instance_id] = link
        await asyncio.Event().wait()

    async def inspect(link: ReadLink) -> None:
        reads[link.session.local.instance_id] = link
        if link.session.outbound:
            await link.receive()
            raise failure("peer unavailable")
        await asyncio.Event().wait()

    async def run() -> None:
        source = MeshDispatch(lambda _: placements, board, reads=inspect)
        sink = MeshDispatch(board=board, reads=inspect)
        left = RoomMesh(a, client, source)
        right = RoomMesh(b, server, sink)
        right.update("layout", 1, [a, b])
        left.update("layout", 1, [a, b])
        try:
            while len(reads) < 2 or len(boards) < 2:
                await asyncio.sleep(0.01)
            request = reads[a.instance_id]
            outgoing = boards[a.instance_id]
            incoming = boards[b.instance_id]
            await reads[b.instance_id].send(b"expiring read")
            while request.current():
                await asyncio.sleep(0.01)
            with pytest.raises(ConnectionError):
                await request.send(b"late")
            await outgoing.send(b"still open")
            assert await incoming.receive() == b"still open"
            placements.clear()
            source.changed("layout")
            while sink.members("layout", a.instance_id):
                await asyncio.sleep(0.01)
            assert incoming.current() and outgoing.current()
        finally:
            await asyncio.gather(left.close(), right.close())

    asyncio.run(asyncio.wait_for(run(), 10))


async def _send_when_ready(link: ReadLink, payload: bytes) -> None:
    # A successful dequeue returns the transport allowance asynchronously.
    while True:
        try:
            await link.send(payload)
            return
        except BlockingIOError:
            await asyncio.sleep(0.01)


@pytest.mark.integration
def test_read_byte_budget_and_expiry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ca = CertificateAuthority.create()
    (tmp_path / "ca").write_bytes(ca.certificate_pem())
    a, client = _node(tmp_path, ca, "a")
    b, server = _node(tmp_path, ca, "b")
    reads: dict[str, ReadLink] = {}
    placements = {"one": "start"}

    class Clock:
        now = 1000.0

        def monotonic(self) -> float:
            return self.now

    clock = Clock()
    monkeypatch.setattr("punt_lux.hub.mesh.dispatch.time", clock)

    async def inspect(link: ReadLink) -> None:
        reads[link.session.local.instance_id] = link
        await asyncio.Event().wait()

    async def run() -> None:
        source = MeshDispatch(lambda _: placements, reads=inspect)
        sink = MeshDispatch(reads=inspect)
        left = RoomMesh(a, client, source)
        right = RoomMesh(b, server, sink)
        right.update("layout", 1, [a, b])
        left.update("layout", 1, [a, b])
        try:
            while len(reads) < 2:
                await asyncio.sleep(0.01)
            sender = reads[a.instance_id]
            receiver = reads[b.instance_id]
            with pytest.raises(ValueError):
                await sender.send(bytes(262143))
            for _ in range(2):
                await sender.send(bytes(262142))
            with pytest.raises(BlockingIOError):
                await sender.send(b"12345")
            placements["one"] = "after"
            source.changed("layout")
            while sink.members("layout", a.instance_id) != placements:
                await asyncio.sleep(0.01)
            clock.now += 15
            await sender.send(b"new")
            assert await receiver.receive() == b"new"
            assert sender.current() and receiver.current()
        finally:
            await asyncio.gather(left.close(), right.close())

    asyncio.run(asyncio.wait_for(run(), 10))


@pytest.mark.integration
def test_independent_read_channel(tmp_path: Path) -> None:
    ca = CertificateAuthority.create()
    (tmp_path / "ca").write_bytes(ca.certificate_pem())
    a, client = _node(tmp_path, ca, "a")
    b, server = _node(tmp_path, ca, "b")
    placements = {"person": "start"}
    boards: dict[str, BoardLink] = {}
    reads: dict[str, ReadLink] = {}
    stopped: set[str] = set()

    async def board(link: BoardLink) -> None:
        boards[link.session.local.instance_id] = link
        await asyncio.Event().wait()

    async def inspections(link: ReadLink) -> None:
        key = link.session.local.instance_id
        reads[key] = link
        try:
            await asyncio.Event().wait()
        finally:
            stopped.add(key)

    async def run() -> None:
        source = MeshDispatch(lambda _: placements, board, reads=inspections)
        sink = MeshDispatch(board=board, reads=inspections)
        left = RoomMesh(a, client, source)
        right = RoomMesh(b, server, sink)
        right.update("layout", 1, [a, b])
        left.update("layout", 1, [a, b])
        try:
            while len(boards) < 2 or len(reads) < 2:
                await asyncio.sleep(0.01)
            first, second = reads[a.instance_id], reads[b.instance_id]
            out, back = boards[a.instance_id], boards[b.instance_id]
            assert first.session is out.session and second.session is back.session
            # A stalled inspector cannot consume the board or presence reservation.
            for n in range(8):
                await first.send(b"listing" + bytes([n]))
            with pytest.raises(BlockingIOError):
                await first.send(b"overflow")
            await out.send(b"board")
            assert await back.receive() == b"board"
            for n in range(4):
                await out.send(b"page" + bytes([n]))
            blocked = asyncio.create_task(out.send(b"next"))
            placements["person"] = "moved"
            source.changed("layout")
            while sink.members("layout", a.instance_id) != placements:
                await asyncio.sleep(0.01)
            assert not blocked.done()
            for n in range(8):
                assert await second.receive() == b"listing" + bytes([n])
            await second.send(b"inspection")
            assert await first.receive() == b"inspection"
            await _send_when_ready(first, b"now available")
            assert await second.receive() == b"now available"
            for n in range(4):
                assert await back.receive() == b"page" + bytes([n])
            await blocked
            assert await back.receive() == b"next"
            waiting = asyncio.create_task(second.receive())
            await asyncio.sleep(0)
            await second.send(b"queued")
            await back.send(b"barrier")
            assert await out.receive() == b"barrier"
            left.update("layout", 2, [a])
            with pytest.raises(ConnectionError):
                await first.receive()
            with pytest.raises(ConnectionError):
                await first.send(b"late")
            with pytest.raises(ConnectionError):
                await waiting
        finally:
            await asyncio.gather(left.close(), right.close())
        assert stopped == {a.instance_id, b.instance_id}

    asyncio.run(asyncio.wait_for(run(), 10))
