"""A malformed read retires only the offending authenticated pair."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from punt_lux.hub.mesh.dispatch import MeshDispatch, ReadLink
from punt_lux.hub.mesh.link import RoomMesh
from punt_lux.operations.peer_reads.exchange import PeerReads
from punt_lux.operations.peer_reads.peers import FramePeers
from punt_lux.operations.peer_reads.rpc import FrameRPC
from punt_lux.operations.room_reads import RoomReads
from punt_lux.trust import CertificateAuthority
from punt_lux.wire.operations.room_frames import RoomFrames
from tests.hub.mesh.link.test_mesh import _node
from tests.operations.test_peer_reads import SCOPE, Pair


@pytest.mark.integration
@pytest.mark.parametrize("short", [True, False], ids=["short", "unknown-prefix"])
def test_bad_read_isolated_to_one_session(tmp_path: Path, short: bool) -> None:
    ca = CertificateAuthority.create()
    (tmp_path / "ca").write_bytes(ca.certificate_pem())
    nodes = [_node(tmp_path, ca, name) for name in "abc"]
    a, b, c = (peer for peer, _ in nodes)
    pair = Pair()
    local = FramePeers(pair.owner, lambda _: (b.instance_id, c.instance_id))
    reads = RoomReads(
        pair.reader.display, pair.reader, PeerReads(lambda _: pair.seat, local.roster)
    )
    pending = asyncio.Event()
    sent = asyncio.Event()

    async def respond(link: ReadLink) -> None:
        if link.session.peer != a:
            await asyncio.Event().wait()
        elif link.session.local == b and not sent.is_set():
            assert (await link.receive()).endswith(b"pending")
            pending.set()
            query = await link.receive()
            assert query.startswith(b"?")
            sent.set()
            await link.send(b"!" + query[1:16] if short else b"X" + query[1:17])
            await asyncio.Event().wait()
        else:
            await FrameRPC(link, pair.owner).run()

    async def run() -> None:
        hubs = [
            RoomMesh(*nodes[0], MeshDispatch(reads=local)),
            RoomMesh(*nodes[1], MeshDispatch(reads=respond)),
            RoomMesh(*nodes[2], MeshDispatch(reads=respond)),
        ]
        try:
            for hub in reversed(hubs):
                hub.update("layout", 1, [a, b, c])
            while not all(local.roster("layout").values()):
                await asyncio.sleep(0.01)
            bad, good = local.roster("layout").values()
            assert bad and good
            other = asyncio.create_task(
                asyncio.to_thread(bad.request, b"pending", current=lambda: True)
            )
            await pending.wait()
            listing = await asyncio.to_thread(reads.listing, SCOPE)
            assert sent.is_set()
            with pytest.raises(ConnectionError):
                await other
            assert isinstance(listing, RoomFrames) and listing.coverage == "partial"
            first, second = listing.frames
            assert first.frame_id == pair.reader.frame.public_id
            assert second.frame_id.endswith(pair.publisher.frame.public_id)
            while not (fresh := local.roster("layout")[b.instance_id]) or fresh is bad:
                await asyncio.sleep(0.01)
            assert not bad.session.current()
            assert fresh.session.session_id != bad.session.session_id
            assert local.roster("layout")[c.instance_id] is good
            recovered = await asyncio.to_thread(reads.listing, SCOPE)
            assert isinstance(recovered, RoomFrames)
            assert recovered.coverage == "complete"
            assert len(recovered.frames) == 3
        finally:
            await asyncio.gather(*(hub.close() for hub in hubs))

    asyncio.run(asyncio.wait_for(run(), 10))
