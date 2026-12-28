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

from fastmcp import Client
from mcp.types import CallToolResult, ImageContent, TextContent
from PIL import Image

from punt_lux.display.connection.raw_frame import RawFrame
from punt_lux.hub.clients import ClientRegistry
from punt_lux.operations.display_connection import HubDisplayConnection
from punt_lux.tools import mcp
from tests.display.rendered_display import RenderedDisplay
from tests.rest._fakes import make_facade

if TYPE_CHECKING:
    import pytest

_READ = "punt_lux.display.screenshot_queue.FramebufferCapture.read_frame"
_RED, _BLUE = (255, 0, 0, 255), (0, 0, 255, 255)


def _painted() -> RawFrame:
    """Return a 4x2 frame, red above blue, stored bottom row first as GL does."""
    return RawFrame(4, 2, bytes(_BLUE) * 4 + bytes(_RED) * 4)


async def _call_tool() -> CallToolResult:
    async with Client(mcp) as client:
        reply: CallToolResult = await client.call_tool_mcp("display_screenshot", {})
        return reply


def _take(display: RenderedDisplay) -> CallToolResult:
    """Call the MCP tool while the test thread paints frames."""
    with ThreadPoolExecutor(max_workers=1) as pool:
        call = pool.submit(asyncio.run, _call_tool())
        while not call.done():
            display.frame()
            # Only the read before the swap: nothing is really swapped here.
            display.loop._turn.before_swap()
        return call.result()


def test_the_mcp_tool_returns_the_painted_pixels(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with RenderedDisplay() as display:
        monkeypatch.setenv("LUX_SOCKET", str(display.served.path))
        registry = ClientRegistry()
        port = HubDisplayConnection(is_running=lambda: True, clients=registry)
        monkeypatch.setattr(
            "punt_lux.tools.tools.OPERATIONS", make_facade(display_port=port)
        )
        with patch(_READ, side_effect=_painted):
            result = _take(display)

    assert not result.is_error
    picture, line = result.content
    assert isinstance(picture, ImageContent)
    assert picture.mime_type == "image/png"
    assert isinstance(line, TextContent)
    assert line.text == "Lux, 4 x 2"
    assert result.structured_content is None
    with Image.open(io.BytesIO(base64.b64decode(picture.data))) as shot:
        rgba = shot.convert("RGBA")
        assert rgba.size == (4, 2)
        assert rgba.getpixel((0, 0)) == _RED
        assert rgba.getpixel((0, 1)) == _BLUE
