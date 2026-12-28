"""Exercise the terminal tunnel with local Unix streams."""

from __future__ import annotations

import asyncio
import json
import struct
import tempfile
from collections.abc import Awaitable, Callable
from contextlib import suppress
from pathlib import Path

import pytest

from punt_lux.hub.handshake_connector import HandshakeConnector
from punt_lux.hub.terminal_tunnel import TerminalTunnel
from punt_lux.kernel.credentials import PeerCredentials
from punt_lux.wire.model import ReadyMessage
from punt_lux.wire.model.frame_header import HEADER_FORMAT, HEADER_SIZE
from punt_lux.wire.model.framing import encode_message

type _Stream = tuple[asyncio.StreamReader, asyncio.StreamWriter]
type _Exercise = Callable[
    [asyncio.Queue[_Stream], asyncio.Queue[_Stream], list[dict[str, object]]],
    Awaitable[None],
]


def _run(exercise: _Exercise, *, answer: str = "accepted", daemon: bool = True) -> None:
    """Run ``exercise`` against a tunnel between a fake Display and daemon."""

    async def main() -> None:
        root = Path(tempfile.mkdtemp(prefix="lux-"))
        displays: asyncio.Queue[_Stream] = asyncio.Queue()
        daemons: asyncio.Queue[_Stream] = asyncio.Queue()
        connects: list[dict[str, object]] = []
        writers: list[asyncio.StreamWriter] = []

        async def greet(
            reader: asyncio.StreamReader, writer: asyncio.StreamWriter
        ) -> None:
            writers.append(writer)
            writer.write(encode_message(ReadyMessage()))
            with suppress(asyncio.IncompleteReadError):
                header = await reader.readexactly(HEADER_SIZE)
                (length,) = struct.unpack(HEADER_FORMAT, header)
                connects.append(json.loads(await reader.readexactly(length)))
                reply = json.dumps({"type": answer, "seq": 1}).encode()
                writer.write(struct.pack(HEADER_FORMAT, len(reply)) + reply)
                displays.put_nowait((reader, writer))

        def accept(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            writers.append(writer)
            daemons.put_nowait((reader, writer))

        dialer = HandshakeConnector(
            name="t", kind="terminal", socket_path=root / "display", auto_spawn=False
        )
        servers = [await asyncio.start_unix_server(greet, root / "display")]
        if daemon:
            servers.append(await asyncio.start_unix_server(accept, root / "pty"))
        try:
            async with TerminalTunnel(dialer, root / "pty").running():
                await exercise(displays, daemons, connects)
        finally:
            for writer in writers:
                writer.close()
            for server in servers:
                server.close()

    asyncio.run(asyncio.wait_for(main(), 15))


@pytest.mark.parametrize("first_close", ["display", "daemon"])
def test_bytes_cross_both_ways_and_the_tunnel_redials(first_close: str) -> None:
    async def exercise(
        displays: asyncio.Queue[_Stream],
        daemons: asyncio.Queue[_Stream],
        connects: list[dict[str, object]],
    ) -> None:
        reader, writer = await displays.get()
        assert connects[0]["kind"] == "terminal"
        await asyncio.sleep(0.05)
        assert daemons.empty()  # no daemon connection until the Display speaks
        request = bytes(range(256)) * 2048
        writer.write(request)
        far_reader, far_writer = await daemons.get()
        assert await far_reader.readexactly(len(request)) == request
        far_writer.write(request[::-1])
        assert await reader.readexactly(len(request)) == request[::-1]
        if first_close == "display":
            writer.close()
            assert await far_reader.read() == b""
        else:
            far_writer.close()
            assert await reader.read() == b""
        await displays.get()

    _run(exercise)


def test_an_unreachable_daemon_closes_the_display_stream() -> None:
    async def exercise(
        displays: asyncio.Queue[_Stream],
        _daemons: asyncio.Queue[_Stream],
        _connects: list[dict[str, object]],
    ) -> None:
        reader, writer = await displays.get()
        writer.write(b"hello")
        assert await reader.read() == b""

    _run(exercise, daemon=False)


def test_a_refused_stream_never_reaches_the_daemon() -> None:
    async def exercise(
        displays: asyncio.Queue[_Stream],
        daemons: asyncio.Queue[_Stream],
        _connects: list[dict[str, object]],
    ) -> None:
        reader, writer = await displays.get()
        writer.write(b"hello")
        assert await reader.read() == b""
        assert daemons.empty()

    _run(exercise, answer="rejected")


def test_a_peer_of_another_user_gets_no_shell(monkeypatch: pytest.MonkeyPatch) -> None:
    inspected: list[bool] = []

    def deny(_cls: object, _peer: object) -> None:
        inspected.append(True)
        raise PermissionError("not the same user")

    monkeypatch.setattr(PeerCredentials, "require_same_user", classmethod(deny))

    async def exercise(
        displays: asyncio.Queue[_Stream],
        daemons: asyncio.Queue[_Stream],
        _connects: list[dict[str, object]],
    ) -> None:
        reader, _ = await displays.get()
        with suppress(ConnectionResetError):  # closed with the acceptance unread
            assert await reader.read() == b""
        assert daemons.empty()

    _run(exercise)
    assert inspected
