"""Exercise the keeper's one-use launch through the SDK and an in-process Hub."""

from __future__ import annotations

import asyncio
from contextlib import ExitStack
from typing import TYPE_CHECKING

import pytest
from fastapi.testclient import TestClient

from punt_lux.client.end_server import EndServer
from punt_lux.client.rest_loopback import LoopbackTransport
from punt_lux.client.rest_transport import HttpResponse, HubUnavailableError
from punt_lux.client.window_launch import WindowLaunch
from punt_lux.hub.hub_lifespan import HubLifespan
from punt_lux.hub.hub_store_factory import hub_display, hub_lifecycle
from punt_lux.hub.luxd import build_app
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.home_paths import LuxHome
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.pty.listed_session import ListedSession
from punt_lux.pty.menu_clients import TerminalClients
from punt_lux.pty.terminal_windows import TerminalWindows, WindowRefusedError
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.identity_headers import ClientHeaders
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.session_callback import SessionCallback

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.client.rest_http_call import HttpCall


@pytest.mark.parametrize("failure", ["before", "after", "stale"])
def test_first_terminal_installation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    paths = HubPaths()
    HubLifespan(paths).record_listening(1)
    ends = EndServer(lambda _frame, _generation: None)
    clients = TerminalClients(ends, LuxHome.resolve().pty_socket)
    windows = TerminalWindows(clients)
    number = {"before": 97, "after": 98, "stale": 99}[failure]
    session = ListedSession(f"tabc.{number}", "work", "running")
    writes: list[HttpCall] = []

    def route(_transport: LoopbackTransport, call: HttpCall) -> HttpResponse:
        if call.method == "PUT":
            writes.append(call)
            if len(writes) == 1 and failure != "after":
                raise HubUnavailableError("before installation")
        if call.path.endswith("/outcome"):
            raise HubUnavailableError("inquiry unavailable")
        reply = http.request(
            call.method, call.path, headers=call.wire_headers(), content=call.body
        )
        if call.method == "PUT" and len(writes) == 1:
            assert reply.status_code == 200, reply.text
            raise HubUnavailableError("after installation")
        return HttpResponse(status=reply.status_code, body=reply.content)

    monkeypatch.setattr(LoopbackTransport, "request", route)
    identity = clients.client().identity
    owner = identity.connection_id
    headers = ClientHeaders.to_wire(identity)
    headers["X-Lux-PTY-Key"] = (paths.dir / "pty.key").read_text()
    frame = ConnectionScopedId.compose(owner, f"terminal-{session.session}")
    with (
        ExitStack() as cleanup,
        TestClient(build_app(), base_url="http://127.0.0.1") as http,
        http.websocket_connect("ws://127.0.0.1/ws", headers=headers) as leg,
    ):
        cleanup.callback(hub_lifecycle.depart, owner)
        cleanup.callback(hub_display.frames.remove_frame, frame)
        leg.receive_json()
        hub_lifecycle.register_callback(
            owner, SessionCallback(id="new", label="New"), UNOBSERVED
        )
        key = hub_display.launches.issue(owner, "a" * 32, "new")
        assert key
        with WindowLaunch(key).serving(), clients.launches.starting():
            clients.launches.started(session.session)
        with pytest.raises(WindowRefusedError):
            asyncio.run(windows.open(session))
        if failure == "stale":
            hub_display.launches.invalidate()
            with pytest.raises(WindowRefusedError, match="no longer pending"):
                asyncio.run(windows.open(session))
            assert not hub_display.frames.has_content(frame)
        else:
            asyncio.run(windows.open(session))
            held = hub_display.frames.presentation_for(SceneId(frame))
            assert held.initial_room == "a" * 32
            assert len(writes) == (1 if failure == "after" else 2)
            asyncio.run(windows.close(session.session))
            assert not hub_display.frames.has_content(frame)
