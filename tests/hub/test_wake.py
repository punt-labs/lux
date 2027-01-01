"""A click reaches the notice socket of the session that asked, and no other.

These drive luxd's assembled app over a real port: a real MCP tool session that
declares its Claude Code process, and a real WebSocket speaking MCP to /wake.
"""

from __future__ import annotations

import contextlib
import json
import logging
import threading
import time
from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager, contextmanager

import anyio
import httpx2
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import TextContent
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

from punt_lux.hub import hub_lifecycle, session_lease
from punt_lux.hub.hub import hub
from punt_lux.hub.inbox_registry import InboxRegistry
from punt_lux.hub.luxd import build_app
from punt_lux.hub.notice_schedule import NoticeSchedule
from punt_lux.hub.wake_transport import WakeTransport
from punt_lux.kernel.claude_process import ClaudeProcess
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model.ids import Topic
from tests.placed_terminal import ORIGIN, ROOM, place, placed_terminal

pytestmark = pytest.mark.integration


@contextmanager
def _running_luxd() -> Generator[int]:
    # log_config=None as luxd runs it, so server errors reach the log capture.
    config = uvicorn.Config(
        build_app(), host="127.0.0.1", port=0, log_level="warning", log_config=None
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=lambda: anyio.run(server.serve), daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.02)
        assert server.started
        yield server.servers[0].sockets[0].getsockname()[1]
    finally:
        server.should_exit = True
        thread.join(timeout=10)


@asynccontextmanager
async def _tools(port: int, process: str) -> AsyncGenerator[ClientSession]:
    headers = {ClaudeProcess.HEADER: process, **ORIGIN.to_headers()}
    url = f"http://127.0.0.1:{port}/mcp"
    async with (
        httpx2.AsyncClient(headers=headers) as http,
        streamable_http_client(url, http_client=http) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        yield session


@asynccontextmanager
async def _notices(port: int, process: str) -> AsyncGenerator[ClientConnection]:
    url = f"ws://127.0.0.1:{port}/wake?process={process}"
    async with connect(url, subprotocols=["mcp"]) as socket:  # type: ignore[list-item]
        request = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-06-18"},
        }
        await socket.send(json.dumps(request))
        reply = json.loads(await socket.recv())
        assert "claude/channel" in reply["result"]["capabilities"]["experimental"]
        initialized = {"jsonrpc": "2.0", "method": "notifications/initialized"}
        await socket.send(json.dumps(initialized))
        yield socket


def _click(process: str) -> bool:
    """Publish a click through the subscription's live Room check."""
    return hub.publish(ConnectionId(process), Topic("t"), {"item": "go"}) == 1


async def _next(socket: ClientConnection, seconds: float = 3) -> str | None:
    with anyio.move_on_after(seconds):
        return str(json.loads(await socket.recv())["method"])
    return None


_NOTICE = "notifications/claude/channel"


def test_a_click_notifies_only_the_session_it_is_for() -> None:
    mine, other = "claude-lux.101.a", "claude-lux-dev.101.a"

    async def _drive(port: int) -> tuple[str | None, str | None]:
        async with (
            _tools(port, mine) as a,
            _tools(port, other) as b,
            _notices(port, mine) as first,
            _notices(port, other) as second,
        ):
            await _subscribed(a)
            await _subscribed(b)
            assert _click(mine)
            return await _next(first), await _next(second, 0.5)

    with _running_luxd() as port, placed_terminal():
        assert anyio.run(_drive, port) == (_NOTICE, None)


def test_a_session_idle_past_its_lease_still_wakes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = "claude-lux.102.a"
    monkeypatch.setitem(session_lease._TTL_BY_KIND, "mcp-session", 1.0)
    monkeypatch.setattr(WakeTransport, "RENEW_SECONDS", 0.2)

    async def _drive(port: int) -> str | None:
        async with _tools(port, process) as session:
            await _subscribed(session)
            async with _notices(port, process) as socket:
                await anyio.sleep(1.6)
                hub_lifecycle.depart_lapsed(frozenset())
                assert _click(process)
                return await _next(socket)

    with _running_luxd() as port, placed_terminal():
        assert anyio.run(_drive, port) == _NOTICE


def test_click_cannot_follow_a_subscriber_into_another_room() -> None:
    process = "claude-lux.114.a"

    async def _drive(port: int) -> None:
        async with (
            _tools(port, process) as session,
            _notices(port, process) as socket,
        ):
            await _subscribed(session)
            place("b" * 32, serial=2)
            assert not _click(process)
            assert await _next(socket, 0.5) is None
            place(ROOM, serial=3)
            assert _click(process)
            assert await _next(socket) == _NOTICE
            await _read_click(session)

    with _running_luxd() as port, placed_terminal():
        anyio.run(_drive, port)


def test_a_session_that_left_and_came_back_still_wakes() -> None:
    process = "claude-lux.103.a"

    async def _drive(port: int) -> str | None:
        async with (
            _tools(port, process) as session,
            _notices(port, process) as socket,
        ):
            await _subscribed(session)
            hub_lifecycle.depart(ConnectionId(process))
            assert not _click(process)
            await _subscribed(session)
            assert _click(process)
            return await _next(socket)

    with _running_luxd() as port, placed_terminal():
        assert anyio.run(_drive, port) == _NOTICE


def test_a_failed_lease_renewal_ends_the_socket_and_says_so(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def _refuse(*_: object) -> None:
        msg = "renewal broke"
        raise RuntimeError(msg)

    monkeypatch.setattr(type(hub_lifecycle), "contact", _refuse)

    async def _drive(port: int) -> int | None:
        url = f"ws://127.0.0.1:{port}/wake?process=claude-lux.104.a"
        async with connect(url) as socket:
            with anyio.move_on_after(3):
                await socket.wait_closed()
            return socket.close_code

    with _running_luxd() as port:
        assert anyio.run(_drive, port) == 1011
    assert "wake connection failed" in caplog.text


@pytest.mark.parametrize(
    ("owner", "method"),
    [(type(hub_lifecycle), "contact"), (InboxRegistry, "watch")],
    ids=["lease-renewal", "channel"],
)
def test_a_programmer_error_is_not_swallowed_and_ends_the_socket(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    owner: type,
    method: str,
) -> None:
    def _broken(*_: object) -> None:
        msg = "a broken rule"
        raise ProgrammerError(msg)

    monkeypatch.setattr(owner, method, _broken)

    async def _drive(port: int) -> int | None:
        url = f"ws://127.0.0.1:{port}/wake?process=claude-lux.113.a"
        async with connect(url) as socket:
            initialized = {"jsonrpc": "2.0", "method": "notifications/initialized"}
            # A renewal that fails at once may close before this is sent.
            with contextlib.suppress(ConnectionClosed):
                await socket.send(json.dumps(initialized))
            with anyio.move_on_after(3):
                await socket.wait_closed()
            return socket.close_code

    with _running_luxd() as port:
        code = anyio.run(_drive, port)
    escaped = [
        record.exc_info[0]
        for record in caplog.records
        if record.name.startswith("uvicorn") and record.exc_info
    ]
    # Raised on, so uvicorn drops the connection with no close frame.
    assert (code, escaped) == (1006, [ProgrammerError])


def test_an_unread_notice_is_repeated_until_the_inbox_is_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = "claude-lux.105.a"
    monkeypatch.setattr(NoticeSchedule, "FIRST_SECONDS", 0.3)
    monkeypatch.setattr(NoticeSchedule, "CAP_SECONDS", 0.3)

    async def _drive(port: int) -> tuple[str | None, str | None, str | None]:
        async with (
            _tools(port, process) as session,
            _notices(port, process) as socket,
        ):
            await _subscribed(session)
            assert _click(process)
            first, again = await _next(socket), await _next(socket)
            await _read_click(session)
            # One repeat may already be on the wire when the read lands.
            await _next(socket, 0.1)
            return first, again, await _next(socket, 1)

    with _running_luxd() as port, placed_terminal():
        assert anyio.run(_drive, port) == (_NOTICE, _NOTICE, None)


def test_a_click_after_the_session_left_with_one_unread_still_wakes() -> None:
    process = "claude-lux.106.a"

    async def _drive(port: int) -> tuple[str | None, str | None]:
        async with (
            _tools(port, process) as session,
            _notices(port, process) as socket,
        ):
            await _subscribed(session)
            assert _click(process)
            first = await _next(socket)
            hub_lifecycle.depart(ConnectionId(process))
            await _subscribed(session)
            assert _click(process)
            return first, await _next(socket)

    with _running_luxd() as port, placed_terminal():
        assert anyio.run(_drive, port) == (_NOTICE, _NOTICE)


def test_a_notice_socket_that_reconnects_first_still_wakes() -> None:
    # After a Hub restart the proxy reconnects and replays its handshake before
    # the session makes any tool call, so the watch precedes the inbox.
    process = "claude-lux.107.a"

    async def _drive(port: int) -> str | None:
        async with (
            _notices(port, process) as socket,
            _tools(port, process) as session,
        ):
            await _subscribed(session)
            assert _click(process)
            return await _next(socket)

    with _running_luxd() as port, placed_terminal():
        assert anyio.run(_drive, port) == _NOTICE


async def _subscribed(session: ClientSession) -> None:
    identified = await session.call_tool(
        "session_identify", {"kind": "mcp-session", "name": "wake"}
    )
    assert not identified.is_error
    subscribed = await session.call_tool("topic_subscribe", {"topic": "t"})
    assert not subscribed.is_error


async def _read_click(session: ClientSession) -> None:
    received = await session.call_tool("topic_recv", {})
    assert not received.is_error
    (block,) = received.content
    assert isinstance(block, TextContent)
    assert block.text == 'event:t:{"item": "go"}'


def test_a_click_after_a_partial_read_wakes_at_once() -> None:
    process = "claude-lux.108.a"

    async def _drive(port: int) -> tuple[str | None, str | None, str | None]:
        async with (
            _tools(port, process) as session,
            _notices(port, process) as socket,
        ):
            await _subscribed(session)
            assert _click(process)
            assert _click(process)
            first, burst = await _next(socket), await _next(socket, 0.5)
            await _read_click(session)
            assert _click(process)
            return first, burst, await _next(socket)

    with _running_luxd() as port, placed_terminal():
        assert anyio.run(_drive, port) == (_NOTICE, None, _NOTICE)


def test_a_read_returns_the_repeat_to_its_first_delay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = "claude-lux.109.a"
    monkeypatch.setattr(NoticeSchedule, "FIRST_SECONDS", 0.3)
    monkeypatch.setattr(NoticeSchedule, "CAP_SECONDS", 30.0)

    async def _drive(port: int) -> str | None:
        async with (
            _tools(port, process) as session,
            _notices(port, process) as socket,
        ):
            await _subscribed(session)
            assert _click(process)
            assert _click(process)
            # The notice and two repeats: the next one is 1.2 s away.
            for _ in range(3):
                assert await _next(socket) == _NOTICE
            await _read_click(session)
            return await _next(socket, 0.8)

    with _running_luxd() as port, placed_terminal():
        assert anyio.run(_drive, port) == _NOTICE


def _unpaired_warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.levelname == "WARNING" and "/mcp" in record.getMessage()
    ]


def test_a_notice_socket_with_no_tool_session_warns_once(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    process = "claude-lux.110.a"
    monkeypatch.setattr(WakeTransport, "RENEW_SECONDS", 0.1)
    caplog.set_level(logging.INFO, logger="punt_lux.hub")

    async def _drive(port: int) -> None:
        async with _notices(port, process):
            await anyio.sleep(0.8)

    with _running_luxd() as port:
        anyio.run(_drive, port)
    (warning,) = _unpaired_warnings(caplog)
    assert process in warning
    assert f"wake connected for {process}" in caplog.text


def test_a_tool_session_that_connects_later_is_not_warned_about(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    process = "claude-lux.111.a"
    monkeypatch.setattr(WakeTransport, "RENEW_SECONDS", 0.5)

    async def _drive(port: int) -> None:
        async with _notices(port, process):
            await anyio.sleep(0.2)
            async with _tools(port, process):
                await anyio.sleep(1.6)

    with _running_luxd() as port:
        anyio.run(_drive, port)
    assert _unpaired_warnings(caplog) == []


def test_a_replaced_notice_socket_stops_repeating(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = "claude-lux.112.a"
    monkeypatch.setattr(NoticeSchedule, "FIRST_SECONDS", 0.2)
    monkeypatch.setattr(NoticeSchedule, "CAP_SECONDS", 0.2)

    async def _drive(port: int) -> tuple[str | None, str | None]:
        async with (
            _tools(port, process) as session,
            _notices(port, process) as old,
        ):
            await _subscribed(session)
            assert _click(process)
            assert await _next(old) == _NOTICE
            async with _notices(port, process) as new:
                taken = await _next(new)
                # One repeat may already be on the wire at the takeover.
                with anyio.move_on_after(0.5):
                    await old.recv()
                return taken, await _next(old, 1)

    with _running_luxd() as port, placed_terminal():
        assert anyio.run(_drive, port) == (_NOTICE, None)


def test_a_malformed_process_header_leaves_the_tools_working(
    caplog: pytest.LogCaptureFixture,
) -> None:
    declared = "claude-lux.1"

    async def _drive(port: int) -> None:
        async with _tools(port, declared) as session:
            await _subscribed(session)
            # The inbox is under an id the Hub generated, not the declared one.
            assert not _click(declared)
            published = await session.call_tool(
                "topic_publish", {"topic": "t", "payload": {"item": "go"}}
            )
            assert not published.is_error
            await _read_click(session)

    with _running_luxd() as port, placed_terminal():
        anyio.run(_drive, port)
    assert "ignoring a malformed X-Lux-Claude-Process header" in caplog.text


@pytest.mark.parametrize("process", ["", "claude-lux.1", "claude-lux.1.a\n", "x.1.a"])
def test_a_malformed_process_value_is_refused(process: str) -> None:
    client = TestClient(build_app(), base_url="http://127.0.0.1:8430")
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("/wake", params={"process": process}),
    ):
        pass
