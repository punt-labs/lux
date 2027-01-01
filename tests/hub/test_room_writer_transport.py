"""An observed process comes from the socket, independent of client declarations."""

from __future__ import annotations

import socket
import subprocess
import sys
from typing import TYPE_CHECKING

import anyio
import httpx
import httpx2
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from websockets.sync.client import connect

from punt_lux.hub.hub_store_factory import hub_display
from punt_lux.hub.room_placement import RoomPlacements
from punt_lux.hub.room_writer import RoomWriter
from punt_lux.hub.terminal_maintenance import TerminalMaintenance
from punt_lux.kernel.client_host import ClientHost
from punt_lux.pty.listed_session import ListedSession
from punt_lux.pty.terminal_scenes import TerminalScenes
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.identity_headers import ClientHeaders
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from tests.hub.test_mcp_transport import _running_luxd
from tests.rest._fakes import DEFAULT_CONNECTION, DEFAULT_IDENTITY

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.wire.operations.room_status import RoomStatus


@pytest.mark.integration
def test_real_rest_and_mcp_calls_attribute_the_same_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observed: list[str | None] = []
    original = RoomPlacements.status

    def capture(rooms: RoomPlacements, scope: Scope) -> RoomStatus:
        observed.append(RoomWriter.identify(scope))
        return original(rooms, scope)

    monkeypatch.setattr(RoomPlacements, "status", capture)

    async def call(port: int) -> None:
        async with (
            streamable_http_client(
                f"http://127.0.0.1:{port}/mcp?session_key=shared"
            ) as (reader, writer),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            assert not (await session.call_tool("room_status", {})).is_error

    with _running_luxd() as port:
        headers = DEFAULT_IDENTITY | {
            "X-Lux-Author": "forged",
            "X-Forwarded-For": "10.1.2.3",
        }
        result = httpx.get(
            f"http://127.0.0.1:{port}/room", headers=headers, trust_env=False
        )
        assert result.is_success
        anyio.run(call, port)
    own = RoomWriter.identify(Scope.in_process(DEFAULT_CONNECTION))
    assert own and observed == [own, own]


@pytest.mark.integration
def test_scene_free_mcp_writer_has_a_held_seat(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    observed: list[str] = []
    original = RoomPlacements.status

    def capture(rooms: RoomPlacements, scope: Scope) -> RoomStatus:
        result = original(rooms, scope)
        with rooms.hold(scope) as seat:
            if seat:
                observed.append(seat.room_id)
        return result

    monkeypatch.setattr(RoomPlacements, "status", capture)
    terminal = "t0a1b2c3d.981"
    window = TerminalScenes().for_session(ListedSession(terminal, "shell", "running"))
    local = window.scene_id
    TerminalMaintenance.publish(tmp_path)
    headers = ClientHeaders.to_wire(ClientIdentity.terminal_daemon(30))
    headers["X-Lux-PTY-Key"] = (tmp_path / "pty.key").read_text()

    async def call(port: int) -> None:
        async with (
            httpx2.AsyncClient(headers={TerminalOrigin.HEADER: terminal}) as http,
            streamable_http_client(
                f"http://127.0.0.1:{port}/mcp?session_key=empty-writer",
                http_client=http,
            ) as (reader, writer),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            assert not (await session.call_tool("room_status", {})).is_error

    with (
        _running_luxd() as port,
        httpx.Client(
            base_url=f"http://127.0.0.1:{port}",
            headers=headers,
            trust_env=False,
        ) as helper,
        connect(f"ws://127.0.0.1:{port}/ws", additional_headers=headers) as listener,
    ):
        listener.recv(timeout=5)
        result = helper.put("/scenes/" + local, json=window.model_dump())
        assert result.is_success, result.text
        try:
            (sid,) = [
                sid for sid in hub_display.live_scene_ids() if sid.endswith(local)
            ]
            assert hub_display.rooms.receive(
                sid,
                sid,
                RoomPlacement(
                    room="b" * 32,
                    layout_id="a" * 32,
                    serial=1,
                    generation=hub_display.frames.generation_of(sid),
                    minimized=False,
                ),
            )
            anyio.run(call, port)
            assert observed == ["b" * 32]
        finally:
            helper.delete("/scenes/" + local)


@pytest.mark.integration
@pytest.mark.parametrize(
    ("host", "family"), [("127.0.0.1", socket.AF_INET), ("::1", socket.AF_INET6)]
)
def test_observed_writer_requires_an_exclusively_held_socket(
    host: str, family: socket.AddressFamily
) -> None:
    origin = Scope.observed(DEFAULT_CONNECTION, ClientHost(host))
    own = RoomWriter.identify(Scope.in_process(DEFAULT_CONNECTION))
    assert own is not None
    with (
        socket.create_server((host, 0), family=family) as listener,
        socket.create_connection(listener.getsockname()[:2], timeout=5) as client,
        listener.accept()[0] as server,
    ):
        observed = origin.from_socket(
            {"client": server.getpeername()[:2], "server": server.getsockname()[:2]}
        )
        assert RoomWriter.identify(observed) == own
        with subprocess.Popen(
            [sys.executable, "-c", "import sys; sys.stdin.buffer.read(1)"],
            stdin=subprocess.PIPE,
            pass_fds=(client.fileno(),),
        ) as other:
            assert other.poll() is None
            assert RoomWriter.identify(observed) is None
            other.communicate(input=b"x", timeout=5)
            assert other.returncode == 0
        assert RoomWriter.identify(observed) == own
