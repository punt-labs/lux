"""A single Room listing must fit inside the CLI's two-second timeout."""

import asyncio
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from unittest.mock import patch

import pytest

from punt_lux.operations import HubPorts
from punt_lux.operations.peer_reads import client
from punt_lux.operations.peer_reads.exchange import PeerReads
from punt_lux.operations.peer_reads.pages import CHUNK, Request
from punt_lux.operations.peer_reads.rpc import FrameRPC
from punt_lux.operations.room_reads import RoomReads
from punt_lux.wire.operations.room_frames import RoomFrames
from tests.operations.test_peer_reads import OWNER, SCOPE, Identity, Link, Pair, Pipe
from tests.rest._fakes import make_client


@dataclass
class Clock:
    now: float = 100.0

    def __call__(self) -> float:
        return self.now


@dataclass
class PagedPeer:
    session: Link
    clock: Clock
    body: bytes
    offsets: list[int] = field(default_factory=list[int])

    def request(self, payload: bytes, *, current: Callable[[], bool]) -> bytes:
        assert current()
        request = Request.decode(payload, self.session)
        self.offsets.append(request.offset)
        self.clock.now += 0.375
        return request.release(self.body, "1")


def test_deadline_spans_peers_and_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    monkeypatch.setattr(client, "monotonic", clock, raising=False)
    pair = Pair()
    local = RoomReads(pair.reader.display, pair.reader).listing(SCOPE)
    assert isinstance(local, RoomFrames)
    body = local.model_dump_json().encode()
    first = PagedPeer(pair.session, clock, body)
    second = PagedPeer(
        Link(Identity("c" * 32), pair.session.local_hello), clock, body + b" " * CHUNK
    )
    third = PagedPeer(Link(Identity("d" * 32), pair.session.local_hello), clock, body)
    roster = {p.session.hello.instance_id: p for p in (first, second, third)}
    peers = PeerReads(lambda _: pair.seat, lambda _: roster)
    result = RoomReads(pair.reader.display, pair.reader, peers).listing(SCOPE)
    assert first.offsets == [0] and second.offsets == [0, CHUNK]
    assert third.offsets == []
    assert isinstance(result, RoomFrames) and result.coverage == "partial"
    assert len(result.frames) == 2
    assert result.frames[0] == local.frames[0]
    assert result.frames[1].frame_id.startswith("peer-")


@pytest.mark.parametrize("moved", [False, True])
def test_expiry_during_send(monkeypatch: pytest.MonkeyPatch, moved: bool) -> None:
    clock = Clock()
    monkeypatch.setattr(client, "monotonic", clock, raising=False)
    pair = Pair()

    async def run() -> None:
        cancelled = asyncio.Event()

        class Blocked(Pipe):
            async def send(self, payload: bytes) -> None:
                if moved:
                    pair.reader.revision += 1
                clock.now += 2
                try:
                    await asyncio.Event().wait()
                finally:
                    cancelled.set()

        rpc = FrameRPC(Blocked(pair.session), pair.owner)
        peers = PeerReads(lambda _: pair.seat, lambda _: {OWNER: rpc})
        reads = RoomReads(pair.reader.display, pair.reader, peers)
        result = await asyncio.to_thread(reads.listing, SCOPE)
        await cancelled.wait()
        assert not rpc._pending and pair.session.current()
        if moved:
            assert result == client.UNAVAILABLE
        else:
            assert isinstance(result, RoomFrames) and result.coverage == "partial"
            assert [f.frame_id for f in result.frames] == [pair.reader.frame.public_id]

    asyncio.run(asyncio.wait_for(run(), 5))


@pytest.mark.slow
def test_stalled_peer_rest_listing_and_link_reuse() -> None:
    pair = Pair()

    async def run() -> None:
        left, right = Pipe(pair.session), Pipe(pair.reverse)
        left.remote, right.remote = right, left
        rpc = FrameRPC(left, pair.owner)
        peers = PeerReads(lambda _: pair.seat, lambda _: {OWNER: rpc})
        reads = RoomReads(pair.reader.display, pair.reader, peers)
        with patch.object(HubPorts, "frame_reader", return_value=reads):
            rest = make_client()
        task = asyncio.create_task(rpc.run())
        try:
            async with asyncio.timeout(2):
                response = await asyncio.to_thread(rest.get, "/frames")
            assert response.status_code == 200, response.text
            result = RoomFrames.model_validate(response.json())
            assert result.coverage == "partial"
            assert [f.frame_id for f in result.frames] == [pair.reader.frame.public_id]
            old = right.inbox.get_nowait()
            assert not rpc._pending
            fresh = asyncio.create_task(asyncio.to_thread(reads.listing, SCOPE))
            new = await right.receive()
            for message in (old, new):
                page = pair.owner.respond(pair.reverse, message[17:])
                await right.send(b"!" + message[1:17] + page)
            complete = await fresh
            assert isinstance(complete, RoomFrames) and complete.coverage == "complete"
            assert len(complete.frames) == 2
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            rest.close()

    asyncio.run(asyncio.wait_for(run(), 5))
