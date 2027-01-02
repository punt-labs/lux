"""Exercise production mesh listeners, dials and sessions over private TCP."""

from __future__ import annotations

import asyncio
import socket
import ssl
from contextlib import suppress
from dataclasses import replace
from pathlib import Path

import pytest

from punt_lux.hub.mesh.link import MeshCredentials, Peer, RoomMesh, RoomSession
from punt_lux.trust import CertificateAuthority
from punt_lux.wire.mesh.framing import RoomFrame
from punt_lux.wire.mesh.hello import RoomHello


def _node(
    root: Path, ca: CertificateAuthority, name: str
) -> tuple[Peer, MeshCredentials]:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        peer = Peer(name * 32, name + ".example", *probe.getsockname())
    key, leaf = ca.issue_leaf(peer.hostname)
    paths = MeshCredentials(root / "ca", root / name, root / (name + ".key"))
    key.save(paths.key)
    leaf.save(paths.cert)
    return peer, paths


@pytest.mark.integration
def test_three_hubs(tmp_path: Path) -> None:
    ca = CertificateAuthority.create()
    (tmp_path / "ca").write_bytes(ca.certificate_pem())
    nodes = [_node(tmp_path, ca, name) for name in "abc"]
    peers = tuple(peer for peer, _ in nodes)
    received: asyncio.Queue[tuple[RoomSession, bytes]] = asyncio.Queue()

    async def exchange(session: RoomSession) -> None:
        await session.send(session.local.instance_id.encode())
        received.put_nowait((session, await session.receive()))
        await session.receive()

    async def run() -> None:
        hubs = [RoomMesh(peer, material, exchange) for peer, material in nodes]
        try:
            for hub in hubs:
                hub.update("layout", 1, peers)
            sessions = dict([await received.get() for _ in range(6)])
            assert {(s.local.instance_id, s.peer.instance_id) for s in sessions} == {
                (a * 32, b * 32) for a in "abc" for b in "abc" if a != b
            }
            for session, body in sessions.items():
                assert body == session.peer.instance_id.encode()
                assert session.local_hello == next(
                    other.hello
                    for other in sessions
                    if other is not session and other.session_id == session.session_id
                )
                assert session.outbound == (
                    session.local.instance_id < session.peer.instance_id
                )
            hubs[0].update("layout", 2, peers[:2])
            hubs[0].update("layout", 1, peers)
            for session in sessions:
                if session.local == peers[0]:
                    assert session.current() == (session.peer == peers[1])
            await hubs[0].close()
            assert all(not s.current() for s in sessions if s.local == peers[0])
            hubs[0] = RoomMesh(*nodes[0], exchange)
            hubs[0].update("layout", 3, peers)
            for _ in range(4):
                new, _body = await received.get()
                assert new.current() and new not in sessions
        finally:
            await asyncio.gather(*(hub.close() for hub in hubs))

    asyncio.run(asyncio.wait_for(run(), 10))


def test_private_only() -> None:
    local = Peer("a" * 32, "one.example", "127.0.0.1", 1234)
    for host in (socket.inet_ntoa(bytes(4)), "::", "8.8.8.8", "localhost", "224.0.0.1"):
        with pytest.raises(ValueError):
            replace(local, host=host)


def test_opt_out_and_roster_bounds(tmp_path: Path) -> None:
    ca = CertificateAuthority.create()
    (tmp_path / "ca").write_bytes(ca.certificate_pem())
    a, material = _node(tmp_path, ca, "a")

    async def unexpected(_: RoomSession) -> None:
        pytest.fail("local consent absent")

    hub = RoomMesh(a, material, unexpected)
    hub.update("layout", 4, [])
    hub.update("layout", 3, [a])
    with pytest.raises(ValueError):
        hub.update("layout", 4, [a])
    with pytest.raises(ValueError):
        hub.update("layout", 5, [a, a])
    with pytest.raises(ValueError):
        hub.update("layout", 5, [replace(a, instance_id=str(n)) for n in range(65)])
    asyncio.run(hub.close())
    with pytest.raises(ValueError):
        hub.update("layout", 6, [a])
    material.key.chmod(0o644)
    with pytest.raises(ValueError):
        material.load(a, outbound=False)


@pytest.mark.integration
@pytest.mark.parametrize("capacity", [3, 4])
def test_withdraw_during_hello(tmp_path: Path, capacity: int) -> None:
    ca = CertificateAuthority.create()
    (tmp_path / "ca").write_bytes(ca.certificate_pem())
    a, client = _node(tmp_path, ca, "a")
    b, server = _node(tmp_path, ca, "b")
    calls: list[RoomSession] = []

    async def hold(session: RoomSession) -> None:
        calls.append(session)

    async def run() -> None:
        hub = RoomMesh(b, server, hold)
        peers = [a, b]
        if capacity == 3:
            peers.append(_node(tmp_path, ca, "c")[0])
        hub.update("layout", 1, peers)
        await asyncio.sleep(0)
        context, _ = client.load(a, outbound=True)
        sockets: list[tuple[asyncio.StreamReader, asyncio.StreamWriter]] = []
        try:
            for _index in range(capacity):
                pair = await asyncio.open_connection(
                    b.host, b.port, ssl=context, server_hostname=b.hostname
                )
                sockets.append(pair)
            extra, writer = await asyncio.open_connection(b.host, b.port)
            try:
                assert await asyncio.wait_for(extra.read(1), 2) == b""
            finally:
                writer.close()
                await writer.wait_closed()
            # Withdrawal closes all in-flight greetings immediately.
            hub.update("layout", 2, [])
            for reader, _writer in sockets:
                assert await reader.read(1) == b""
            assert not calls
            with pytest.raises(OSError):
                await asyncio.open_connection(b.host, b.port)
        finally:
            await hub.close()
            for _, active in sockets:
                active.close()
                await active.wait_closed()

    asyncio.run(asyncio.wait_for(run(), 10))


@pytest.mark.integration
def test_wrong_peer(tmp_path: Path) -> None:
    ca = CertificateAuthority.create()
    (tmp_path / "ca").write_bytes(ca.certificate_pem())
    a, client = _node(tmp_path, ca, "a")
    b, server = _node(tmp_path, ca, "b")
    impostor, wrong = _node(tmp_path, ca, "c")
    calls: list[RoomSession] = []

    async def reject(session: RoomSession) -> None:
        calls.append(session)

    async def probe(
        context: ssl.SSLContext,
        hello: RoomHello,
        *,
        rejection_errors: tuple[type[OSError], ...] = (),
    ) -> None:
        reader, writer = await asyncio.open_connection(
            b.host, b.port, ssl=context, server_hostname=b.hostname
        )
        try:
            writer.write(RoomFrame(hello.encode()).encode())
            with suppress(*rejection_errors):
                assert await reader.read(1) == b""
        finally:
            writer.close()
            with suppress(*rejection_errors):
                await writer.wait_closed()

    async def run() -> None:
        hub = RoomMesh(b, server, reject)
        hub.update("layout", 1, [a, b])
        await asyncio.sleep(0)
        try:
            hello = RoomHello("layout", a.hostname, a.instance_id, b.instance_id, 1)
            context, _ = client.load(a, outbound=True)
            await probe(context, replace(hello, layout_id="foreign"))
            await probe(context, replace(hello, target="other"))
            await probe(context, replace(hello, instance_id="other"))
            foreign, _ = wrong.load(impostor, outbound=True)
            await probe(foreign, hello)
            context.set_alpn_protocols(["unrelated/1"])
            await probe(
                context,
                hello,
                rejection_errors=(ConnectionResetError, BrokenPipeError, ssl.SSLError),
            )
            assert not calls
        finally:
            await hub.close()

    asyncio.run(asyncio.wait_for(run(), 10))


@pytest.mark.integration
def test_pair_duplicate_expiry_and_rotation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ca = CertificateAuthority.create()
    (tmp_path / "ca").write_bytes(ca.certificate_pem())
    a, client = _node(tmp_path, ca, "a")
    b, server = _node(tmp_path, ca, "b")
    sessions: asyncio.Queue[RoomSession] = asyncio.Queue()

    async def hold(session: RoomSession) -> None:
        sessions.put_nowait(session)
        await session.receive()

    async def run() -> None:
        left = RoomMesh(a, client, hold)
        right = RoomMesh(b, server, hold)
        right.update("layout", 3, [a, b])
        left.update("layout", 1, [a, b])
        try:
            first, second = await sessions.get(), await sessions.get()
            assert first.session_id == second.session_id
            context, _ = client.load(a, outbound=True)
            reader, writer = await asyncio.open_connection(
                b.host, b.port, ssl=context, server_hostname=b.hostname
            )
            try:
                hello = RoomHello("layout", a.hostname, a.instance_id, b.instance_id, 1)
                writer.write(RoomFrame(hello.encode()).encode())
                size = RoomFrame.length(await reader.readexactly(4))
                assert (
                    RoomHello.decode(await reader.readexactly(size)).instance_id
                    == b.instance_id
                )
                assert await reader.read(1) == b""
            finally:
                writer.close()
                await writer.wait_closed()
            assert first.current() and second.current() and sessions.empty()
            with monkeypatch.context() as clock:
                clock.setattr(
                    "punt_lux.hub.mesh.link.session.time.time", lambda: 10**11
                )
                assert not first.current()
                with pytest.raises(ConnectionError):
                    await first.send(b"stale")
            key, leaf = ca.issue_leaf(a.hostname)
            key.save(client.key)
            leaf.save(client.cert)
            assert not (first if first.local == a else second).current()
            fresh, remote = await sessions.get(), await sessions.get()
            assert fresh.session_id == remote.session_id != first.session_id
            (tmp_path / "ca").write_bytes(
                CertificateAuthority.create().certificate_pem()
            )
            assert not fresh.current() and not remote.current()
            with pytest.raises(ValueError):
                client.load(a, outbound=True)
        finally:
            await asyncio.gather(left.close(), right.close())

    asyncio.run(asyncio.wait_for(run(), 10))
