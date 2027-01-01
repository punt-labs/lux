"""The read-only MCP tools — introspection and the display fact reader.

``_core.OPERATIONS`` is read at call time (never imported by value), so the
characterization corpus can rebind it at an isolated store.
"""

from __future__ import annotations

import asyncio

from fastmcp.exceptions import ToolError
from fastmcp.tools import ToolResult
from mcp.types import ImageContent, TextContent

from punt_lux.commands import (
    Ctx as CommandCtx,
    ErrorOps,
    EventOps,
    MenuOps,
    PingOps,
    SceneOps,
    ScreenshotOps,
    SessionOps,
    display_screenshot as display_screenshot_command,
    error_ls as error_ls_command,
    event_ls as event_ls_command,
    menu_ls as menu_ls_command,
    ping as ping_command,
    scene_inspect as scene_inspect_command,
    session_ls as session_ls_command,
)
from punt_lux.commands._faults import render_screenshot_fault
from punt_lux.tools import tools as _core
from punt_lux.tools.display_parts import (
    DisplayPart,
    DisplayPartReader,
    DisplayPartResult,
)
from punt_lux.tools.server import mcp
from punt_lux.wire.operations import (
    ClientList,
    FrameStates,
    InspectScope,
    MenuList,
    OpError,
    RecentErrors,
    RecentEvents,
    SceneInspection,
    SceneList,
)
from punt_lux.wire.operations.room_status import RoomStatus

__all__ = [
    "get_display_info",
    "inspect_scene",
    "list_clients",
    "list_errors",
    "list_frames",
    "list_menus",
    "list_recent_events",
    "list_scenes",
    "ping",
    "room_status",
    "screenshot",
]


@mcp.tool(name="ping")
async def ping() -> str:
    """Check whether the display server responds. Returns "pong rtt=X.XXXs" with the
    round-trip time in seconds; raises a tool error if the display does not answer
    in time or its reply is invalid.
    """
    ctx: CommandCtx[PingOps] = CommandCtx(
        ops=_core.OPERATIONS, identity=_core._identity()
    )
    result = await ping_command(ctx)
    if result.error:
        raise ToolError(result.text)
    return result.text


@mcp.tool(name="scene_inspect")
def inspect_scene(
    scene_id: str, *, want_geometry: bool = False
) -> SceneInspection | OpError:
    """Inspect the Hub's element tree for a scene you installed; scene_id is your local
    id from scene_show. Returns element state with defaults. Set want_geometry to
    add the painted screen rectangles of the last frame (unpainted elements are
    omitted; geometry.kind is "unavailable" when it cannot be had). An invalid,
    unknown, or unowned scene returns an error.
    """
    ctx: CommandCtx[SceneOps] = CommandCtx(
        ops=_core.OPERATIONS, identity=_core._identity()
    )
    return asyncio.run(
        scene_inspect_command.execute(
            ctx,
            scene_id,
            scope=_core.scope(),
            facts=InspectScope(want_geometry=want_geometry),
        )
    )


@mcp.tool(name="scene_ls")
def list_scenes(*, want_visibility: bool = False) -> SceneList:
    """List all active scenes and frames in the Hub's store: scenes (scene_id,
    element_count, frame_id, owners) and frames (frame_id, title, scene_count,
    scene_ids, layout). Set want_visibility to also report whether the display shows
    each frame on_screen or docked (minimized); that costs a display round trip, so
    otherwise each frame reads not_requested.
    """
    return _core.OPERATIONS.list_scenes(InspectScope(want_visibility=want_visibility))


@mcp.tool(name="frame_ls")
def list_frames() -> FrameStates | OpError:
    """List the display's frames and where each is shown now: on_screen, or docked
    (minimized; a docked frame keeps its content). It reads the live display and
    returns an error if the display is unavailable.
    """
    return _core.OPERATIONS.list_frames()


@mcp.tool(name="display_screenshot")
def screenshot() -> ToolResult:
    """Capture the display's next painted frame and return the picture as a PNG image,
    with one line naming its size. Use it to see rendered pixels, not just installed
    content (scene_inspect shows that). A screen too large to send is shrunk, and
    the line says so. Raises a tool error if the display is not running, does not
    answer in time, cannot read its framebuffer, or another capture is waiting.
    """
    ctx: CommandCtx[ScreenshotOps] = CommandCtx(
        ops=_core.OPERATIONS, identity=_core._identity()
    )
    shot = asyncio.run(display_screenshot_command.execute(ctx))
    if isinstance(shot, OpError):
        raise ToolError(render_screenshot_fault(shot).text)
    return ToolResult(
        content=[
            ImageContent(type="image", data=shot.png, mime_type="image/png"),
            TextContent(type="text", text=shot.caption),
        ]
    )


@mcp.tool(name="display_info")
def get_display_info(
    part: DisplayPart = "meta", repo: str | None = None
) -> DisplayPartResult:
    """Read live display facts chosen by part: meta (default; backend, resolution, FPS,
    PID, uptime), window (opacity, font scale, decorations, idle FPS), theme (active
    and available names), state (your scenes' transient widget and frame state),
    link (the Hub's view of the display connection, no display contact), mode
    (display on or off preference). repo, your absolute project path, is required
    for mode and refused for every other part. Every part returns its state or an
    operation error.
    """
    reader = DisplayPartReader(_core.OPERATIONS, _core._identity(), _core.scope())
    return reader.read(part, repo)


@mcp.tool(name="room_status")
def room_status() -> RoomStatus:
    """Return your Room and its local participants, or no Room and an empty list."""
    return _core.OPERATIONS.room_status(scope=_core.scope())


@mcp.tool(name="session_ls")
def list_clients() -> ClientList | OpError:
    """List the Hub's active connections and their scopes. The result covers Hub
    sessions, not display frames.
    """
    ctx: CommandCtx[SessionOps] = CommandCtx(
        ops=_core.OPERATIONS, identity=_core._identity()
    )
    return asyncio.run(session_ls_command.execute(ctx))


@mcp.tool(name="menu_ls")
def list_menus() -> MenuList | OpError:
    """Inspect the menu entries stored by the Hub, without contacting the display."""
    ctx: CommandCtx[MenuOps] = CommandCtx(
        ops=_core.OPERATIONS, identity=_core._identity()
    )
    return asyncio.run(menu_ls_command.execute(ctx))


@mcp.tool(name="event_ls")
def list_recent_events(count: int = 50) -> RecentEvents | OpError:
    """Read recent interaction events from the display. count is how many to return,
    from zero up to the latest 200 (default 50). A negative count or a display
    failure returns an operation error.
    """
    ctx: CommandCtx[EventOps] = CommandCtx(
        ops=_core.OPERATIONS, identity=_core._identity()
    )
    return asyncio.run(event_ls_command.execute(ctx, count))


@mcp.tool(name="error_ls")
def list_errors(count: int = 20) -> RecentErrors | OpError:
    """Read recent display-side errors for troubleshooting. count is how many to
    return, from zero up to the latest 100 (default 20). A negative count or a
    display failure returns an operation error.
    """
    ctx: CommandCtx[ErrorOps] = CommandCtx(
        ops=_core.OPERATIONS, identity=_core._identity()
    )
    return asyncio.run(error_ls_command.execute(ctx, count))
