"""Exercise the terminal relay with local Unix streams."""

from __future__ import annotations

import asyncio
import socket
import stat
import tempfile
from pathlib import Path

import pytest

from punt_lux.hub.terminal_relay import TerminalRelay
from punt_lux.kernel.credentials import PeerCredentials


def test_listener_replaces_stale_socket_and_unlinks_on_stop() -> None:
    async def exercise() -> None:
        path = Path(tempfile.mkdtemp(prefix="lux-")) / "relay"
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stale:
            stale.bind(str(path))
        async with TerminalRelay(path, path.with_name("pty")).running():
            assert stat.S_IMODE(path.stat().st_mode) == 0o600
            assert path.is_socket()
            with pytest.raises(OSError, match="relay is live"):
                async with TerminalRelay(path, path.with_name("pty")).running():
                    pytest.fail("a second relay replaced the live listener")
        assert not path.exists()

    asyncio.run(exercise())


@pytest.mark.parametrize("first_close", ["client", "upstream", "listener"])
def test_both_directions_and_teardown(first_close: str) -> None:
    async def exercise() -> None:
        root = Path(tempfile.mkdtemp(prefix="lux-"))
        clients: asyncio.Queue[tuple[asyncio.StreamReader, asyncio.StreamWriter]] = (
            asyncio.Queue()
        )

        def accept(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            clients.put_nowait((reader, writer))

        server = await asyncio.start_unix_server(accept, root / "pty")
        async with server:
            async with TerminalRelay(root / "relay", root / "pty").running():
                reader, writer = await asyncio.open_unix_connection(root / "relay")
                far_reader, far_writer = await clients.get()
                try:
                    request = bytes(range(256)) * 2048
                    response = request[::-1]
                    writer.write(request)
                    far_writer.write(response)
                    assert await far_reader.readexactly(len(request)) == request
                    assert await reader.readexactly(len(response)) == response
                    if first_close == "client":
                        writer.close()
                        assert await far_reader.read() == b""
                    elif first_close == "upstream":
                        far_writer.close()
                        assert await reader.read() == b""
                except BaseException:
                    writer.close()
                    far_writer.close()
                    await asyncio.gather(writer.wait_closed(), far_writer.wait_closed())
                    raise
            if first_close == "listener":
                assert await reader.read() == await far_reader.read() == b""
            writer.close()
            far_writer.close()
            await asyncio.gather(writer.wait_closed(), far_writer.wait_closed())

    asyncio.run(asyncio.wait_for(exercise(), 5))


@pytest.mark.parametrize("reject_client", [False, True])
def test_failed_admission_closes_client(
    monkeypatch: pytest.MonkeyPatch, *, reject_client: bool
) -> None:
    async def exercise() -> None:
        root = Path(tempfile.mkdtemp(prefix="lux-"))
        upstream = root / "pty"
        inspected = []

        def deny(_peer: socket.socket) -> None:
            inspected.append(True)
            raise PermissionError("not the same user")

        if reject_client:
            monkeypatch.setattr(PeerCredentials, "require_same_user", deny)

        async with TerminalRelay(root / "relay", upstream).running():
            reader, writer = await asyncio.open_unix_connection(root / "relay")
            try:
                assert await reader.read() == b""
            finally:
                writer.close()
                await writer.wait_closed()
        assert bool(inspected) is reject_client

    asyncio.run(asyncio.wait_for(exercise(), 5))
