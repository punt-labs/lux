"""A screenshot crosses the whole path: painted frame, socket, Hub, MCP tool.

The caller gets the picture itself, so the pixels are read back from what the
MCP client received, never from a file on the Display's machine.
"""

from __future__ import annotations

import asyncio
import base64
import io
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from fastmcp import Client
from mcp.types import CallToolResult, ImageContent, TextContent
from PIL import Image

from punt_lux.display.connection.raw_frame import RawFrame
from punt_lux.display.framebuffer_capture import FramebufferCapture
from punt_lux.display.tiling.tile_action import SwitchRoom
from punt_lux.hub.clients import ClientRegistry
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.operations.display_connection import HubDisplayConnection
from punt_lux.tools import mcp
from punt_lux.tools.server import bind_session, unbind_session
from tests.display.rendered_display import RenderedDisplay
from tests.operations.test_room_access import ALICE, Placement
from tests.rest._fakes import make_facade

if TYPE_CHECKING:
    from collections.abc import Callable

_RED, _BLUE = (255, 0, 0, 255), (0, 0, 255, 255)


def _painted() -> RawFrame:
    """Return a 4x2 frame, red above blue, stored bottom row first as GL does."""
    return RawFrame(4, 2, bytes(_BLUE) * 4 + bytes(_RED) * 4)


async def _call_tool() -> CallToolResult:
    binding = bind_session(ALICE.connection_id, UNOBSERVED)
    try:
        async with Client(mcp) as client:
            reply: CallToolResult = await client.call_tool_mcp("display_screenshot", {})
            return reply
    finally:
        unbind_session(binding)


def _take(display: RenderedDisplay) -> CallToolResult:
    """Call the MCP tool while the test thread paints frames."""
    with ThreadPoolExecutor(max_workers=1) as pool:
        call = pool.submit(asyncio.run, _call_tool())
        while not call.done():
            display.frame()
            # Only the read before the swap: nothing is really swapped here.
            display.loop._turn.before_swap()
        return call.result()


@pytest.mark.parametrize("visit", ["resident", "unplaced", "leave-return"])
def test_the_mcp_tool_returns_the_painted_pixels(
    monkeypatch: pytest.MonkeyPatch,
    visit: str,
) -> None:
    with RenderedDisplay() as display:
        monkeypatch.setenv("LUX_SOCKET", str(display.served.path))
        layout = display.loop._tiles._layout
        blue = layout.rooms.room(1)
        blue.rename("Blue")
        layout.apply(SwitchRoom(2))
        gold = layout.rooms.current
        gold.rename("Gold")
        placement = Placement()
        placement.move("" if visit == "unplaced" else blue.id)
        registry = ClientRegistry()
        port = HubDisplayConnection(is_running=lambda: True, clients=registry)
        monkeypatch.setattr(
            "punt_lux.tools.tools.OPERATIONS",
            make_facade(
                factory=placement.factory, rooms=placement.access, display_port=port
            ),
        )

        def offscreen(paint: Callable[[], None]) -> RawFrame:
            # Only GL is absent. The Display resolves and labels the actual Room.
            assert layout.rooms.current is gold
            paint()
            if visit == "leave-return":
                placement.move(gold.id)
                placement.move(blue.id)
            return _painted()

        with patch.object(
            FramebufferCapture, "offscreen", side_effect=offscreen
        ) as read:
            result = _take(display)
        assert layout.rooms.current is gold
        assert read.call_count == (0 if visit == "unplaced" else 1)

    if visit != "resident":
        assert result.is_error
        assert all(isinstance(item, TextContent) for item in result.content)
        assert "Blue" not in str(result.content) and "Gold" not in str(result.content)
        return
    assert not result.is_error
    picture, line = result.content
    assert isinstance(picture, ImageContent)
    assert picture.mime_type == "image/png"
    assert isinstance(line, TextContent)
    assert line.text == "Lux, 4 x 2, Room 1 Blue"
    assert result.structured_content is None
    with Image.open(io.BytesIO(base64.b64decode(picture.data))) as shot:
        rgba = shot.convert("RGBA")
        assert rgba.size == (4, 2)
        assert rgba.getpixel((0, 0)) == _RED
        assert rgba.getpixel((0, 1)) == _BLUE
