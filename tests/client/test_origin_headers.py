"""A ``lux`` command and the library say which terminal they run in."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, cast

import pytest
from websockets.asyncio.server import serve

from punt_lux.client._rest_transport import _RestTransport
from punt_lux.client.facade import LuxClient
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.wire.model.client_identity import ClientIdentity, ClientKind
from punt_lux.wire.model.messages.listen import ReadyFrame
from punt_lux.wire.model.terminal_origin import TerminalOrigin

if TYPE_CHECKING:
    from websockets.asyncio.server import ServerConnection

    from punt_lux.client.rest_transport import HttpTransport

_SESSION = "0a1b2c3d.1"
_NAMES = {"applet": "lux · repo · #1 · program"}


def _sent(kind: ClientKind) -> str:
    """Return the origin a ``kind`` client stamps on its requests."""
    client = _RestTransport(
        cast("HttpTransport", object()),
        ClientIdentity(kind=kind, name=_NAMES.get(kind, "n")),
    )
    return client.headers.get(TerminalOrigin.HEADER, "")


@pytest.fixture(autouse=True)
def _terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LUX_TERM_SESSION", _SESSION)
    monkeypatch.delenv("TMUX", raising=False)


@pytest.mark.parametrize("kind", ["cli", "mcp-session"])
def test_a_command_or_a_session_says_its_terminal(kind: ClientKind) -> None:
    assert _sent(kind) == _SESSION


@pytest.mark.parametrize("kind", ["applet", "app"])
def test_a_daemon_or_applet_says_none(kind: ClientKind) -> None:
    assert _sent(kind) == ""


def test_inside_tmux_none_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TMUX", "/tmp/tmux-1000/default,1,0")
    assert _sent("cli") == ""


def test_outside_a_lux_terminal_none_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LUX_TERM_SESSION")
    assert _sent("cli") == ""


@pytest.mark.integration
@pytest.mark.parametrize(
    ("kind", "origin", "tmux", "expected"),
    [
        ("app", TerminalOrigin("0a1b2c3d.2"), False, "0a1b2c3d.2"),
        ("app", None, False, None),
        ("cli", None, False, _SESSION),
        ("cli", None, True, None),
    ],
)
def test_listener_keeps_the_request_origin_across_reconnects(
    monkeypatch: pytest.MonkeyPatch,
    kind: ClientKind,
    origin: TerminalOrigin | None,
    tmux: bool,
    expected: str | None,
) -> None:
    if tmux:
        monkeypatch.setenv("TMUX", "/tmp/tmux-1000/default,1,0")
    seen: list[str | None] = []

    async def handshake(socket: ServerConnection) -> None:
        assert socket.request is not None
        seen.append(socket.request.headers.get(TerminalOrigin.HEADER))
        await socket.send(ReadyFrame(connection_id="listener").model_dump_json())

    async def listen() -> None:
        async with serve(handshake, "127.0.0.1", 0) as server:
            paths = HubPaths()
            paths.prepare()
            paths.port_path.write_text(str(server.sockets[0].getsockname()[1]))
            client = LuxClient.for_identity(
                ClientIdentity(kind=kind, name="listener"), origin=origin
            )
            # Starting the listener later must not change the REST client's origin.
            monkeypatch.delenv("TMUX", raising=False)
            monkeypatch.setenv("LUX_TERM_SESSION", "0a1b2c3d.3")

            def connected() -> None:
                if len(seen) >= 2:
                    listener.stop()

            listener = client.listener(
                on_callback=lambda _name: None,
                on_event=lambda _topic, _payload: None,
                on_connect=connected,
            )
            async with asyncio.timeout(5):
                await listener.listen()

    asyncio.run(listen())
    assert seen == [expected, expected]
