"""Exercise the installed CLI, SDK and MCP dispatch against isolated Hub state."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import threading
from pathlib import Path

import pytest
import uvicorn
from fastapi import FastAPI
from fastmcp import Client

from punt_lux.client.facade import LuxClient
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.operations.room_requests import RoomAccess
from punt_lux.rest import RestSurface
from punt_lux.tools import tools
from punt_lux.tools.server import bind_session, mcp, unbind_session
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.identity_headers import ClientHeaders
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from punt_lux.wire.operations.room_frames import FrameInspection, RoomFrames
from tests.hub.test_room_placement import BLUE, SESSION
from tests.live_luxd import until
from tests.rest._fakes import ForbiddenPort, make_client, make_facade


@pytest.mark.integration
def test_local_readers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("LUX_SOCKET", str(tmp_path / "unused.sock"))
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("TMUX_PANE", raising=False)
    monkeypatch.setenv("LUX_TERM_SESSION", SESSION)
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    helper = ClientIdentity.terminal_daemon(30)
    daemon = make_client(factory=store, identity=ClientHeaders.to_wire(helper))
    name = f"terminal-{SESSION}"
    assert daemon.put(
        f"/scenes/{name}",
        json={
            "scene_id": name,
            "elements": [{"id": "shell", "kind": "terminal", "session": SESSION}],
        },
    ).is_success
    key = ConnectionScopedId.compose(helper.connection_id, name)
    decision = RoomPlacement(
        layout_id="c" * 32,
        room=BLUE,
        minimized=False,
        serial=1,
        generation=store.display.frames.generation_of(key),
    )
    assert store.display.rooms.receive(key, key, decision)
    access = RoomAccess(store.display, store.display.rooms)
    writer = make_client(factory=store, rooms=access)
    body = {
        "scene_id": "results",
        "frame": {"frame_id": "panel"},
        "elements": [{"kind": "text", "id": "output", "content": "test_save"}],
    }
    assert writer.put(
        "/scenes/results", json=body, headers={TerminalOrigin.HEADER: SESSION}
    ).is_success
    ops = make_facade(factory=store, display_port=ForbiddenPort(), rooms=access)
    app = FastAPI()
    RestSurface(ops).mount(app)
    monkeypatch.setattr(tools, "OPERATIONS", ops)
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        until(lambda: server.started)
        paths = HubPaths()
        paths.prepare()
        paths.port_path.write_text(str(server.servers[0].sockets[0].getsockname()[1]))
        client = LuxClient.connect()
        listing = asyncio.run(client.frame.ls())
        assert isinstance(listing, RoomFrames)
        assert SESSION not in listing.model_dump_json()
        [terminal_id] = [f.frame_id for f in listing.frames if f.title != "results"]
        terminal = asyncio.run(client.frame.inspect(terminal_id))
        assert isinstance(terminal, FrameInspection)
        assert terminal.scenes[0].elements[0].kind == "terminal"
        assert SESSION not in terminal.model_dump_json()
        assert (
            SESSION
            not in writer.get(
                "/display/frames", headers={TerminalOrigin.HEADER: SESSION}
            ).text
        )
        [frame_id] = [f.frame_id for f in listing.frames if f.title == "results"]
        inspected = asyncio.run(client.frame.inspect(frame_id))
        assert isinstance(inspected, FrameInspection)
        assert inspected.scenes[0].elements[0].resolved_props["content"] == "test_save"
        for args, expected in [(["ls"], listing), (["inspect", frame_id], inspected)]:
            command = [
                str(Path(sys.executable).with_name("lux")),
                "frame",
                *args,
                "--json",
            ]
            response = subprocess.run(
                command, capture_output=True, check=True, timeout=30
            )
            assert json.loads(response.stdout) == expected.model_dump(mode="json")
        binding = bind_session("reader", UNOBSERVED, TerminalOrigin(SESSION))
        try:
            asyncio.run(_mcp(listing, inspected))
        finally:
            unbind_session(binding)
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        assert not thread.is_alive()


async def _mcp(listing: RoomFrames, inspected: FrameInspection) -> None:
    async with Client(mcp) as session:
        await session.call_tool(
            "session_identify", {"kind": "mcp-session", "name": "Bob"}
        )
        frames = await session.call_tool("frame_ls", {})
        assert frames.structured_content == {"result": listing.model_dump(mode="json")}
        result = await session.call_tool(
            "frame_inspect", {"frame_id": inspected.frame_id}
        )
        assert result.structured_content == {
            "result": inspected.model_dump(mode="json")
        }
