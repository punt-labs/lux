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
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.rest import RestSurface
from punt_lux.tools import tools
from punt_lux.tools.server import mcp
from punt_lux.wire.operations.room_frames import FrameInspection, RoomFrames
from tests.live_luxd import until
from tests.rest._fakes import ForbiddenPort, make_client, make_facade
from tests.test_room_inspection import Placement


@pytest.mark.integration
def test_local_readers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("LUX_SOCKET", str(tmp_path / "unused.sock"))
    monkeypatch.delenv("DISPLAY", raising=False)
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    writer = make_client(factory=store)
    body = {
        "scene_id": "results",
        "frame": {"frame_id": "panel"},
        "elements": [{"kind": "text", "id": "output", "content": "test_save"}],
    }
    assert writer.put("/scenes/results", json=body).is_success
    rooms = Placement(store)
    ops = make_facade(factory=store, rooms=rooms, display_port=ForbiddenPort())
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
        assert listing.frames[0].frame_id == rooms.key
        inspected = asyncio.run(client.frame.inspect(rooms.key))
        assert isinstance(inspected, FrameInspection)
        assert inspected.scenes[0].elements[0].resolved_props["content"] == "test_save"
        for args, expected in [(["ls"], listing), (["inspect", rooms.key], inspected)]:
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
        asyncio.run(_mcp(listing, inspected))
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        assert not thread.is_alive()


async def _mcp(listing: RoomFrames, inspected: FrameInspection) -> None:
    async with Client(mcp) as session:
        frames = await session.call_tool("frame_ls", {})
        assert frames.structured_content == {"result": listing.model_dump(mode="json")}
        result = await session.call_tool(
            "frame_inspect", {"frame_id": inspected.frame_id}
        )
        assert result.structured_content == {
            "result": inspected.model_dump(mode="json")
        }
