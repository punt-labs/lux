"""The state-changing MCP tools for scene writes.

``show``/``update`` write scenes, ``clear``/``clear_scene`` empty them, and
``identify`` declares the caller. Display/menu/config and frame state changes
live in ``display_write_tools`` and the frame tools in ``frame_tools``, so no
module mixes concerns.

``_core.OPERATIONS`` and the shared formatters are read at call time, never
imported by value: the characterization corpus rebinds
``punt_lux.tools.tools.OPERATIONS`` to route at an isolated store, and a
value-import would freeze the production facade past that rebind (the shape
``composite_tools`` established).
"""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from punt_lux.commands import (
    Ctx as CommandCtx,
    SceneOps,
    SessionOps,
    scene_clear as scene_clear_command,
    scene_clear_all as scene_clear_all_command,
    scene_show as scene_show_command,
    scene_update as scene_update_command,
    session_identify as session_identify_command,
)
from punt_lux.tools import tools as _core
from punt_lux.tools._signal import signal
from punt_lux.tools.server import current_client_host, mcp
from punt_lux.wire.model.scene_presentation import SceneLayout
from punt_lux.wire.operations import RenderRequest, UpdateRequest

__all__ = [
    "clear",
    "clear_scene",
    "identify",
    "show",
    "update",
]


def _host_fields(host: str | None) -> dict[str, str]:
    """Prefer a declared host, leaving the model default for an unobserved peer."""
    if host is not None:
        return {"host": host}
    observed = current_client_host().address
    return {"host": observed} if observed else {}


@mcp.tool(name="session_identify")
def identify(
    kind: str,
    name: str,
    repo: str | None = None,
    agent: str | None = None,
    host: str | None = None,
    friendly: str | None = None,
) -> str:
    """Declare who this session is so the Hub attributes the UI it installs. kind is
    "mcp-session", "cli", or "app"; name is the label introspection shows; repo is your
    project's absolute path (omit when headless); agent is your persona handle; host is
    your machine, defaulting to the address your connection arrived from (a tunnel's
    end), so declare it to be told apart. friendly is an optional public menu
    label, independent of the connection ID. Returns "identified:<name>"; a rejected
    declaration raises a tool error.
    """
    ctx: CommandCtx[SessionOps] = CommandCtx(
        ops=_core.OPERATIONS, identity=_core._identity()
    )
    declaration: dict[str, object] = {
        "kind": kind,
        "name": name,
        "repo": repo,
        "agent": agent,
        "friendly": friendly,
        **_host_fields(host),
    }
    result = asyncio.run(
        session_identify_command(ctx, declaration, scope=_core.scope())
    )
    return signal(result)


@mcp.tool(name="scene_show")
def show(
    scene_id: str,
    elements: list[dict[str, Any]],
    title: str | None = None,
    layout: SceneLayout = "single",
    frame_id: str | None = None,
    frame_title: str | None = None,
    frame_size: list[int] | None = None,
    frame_flags: dict[str, bool] | None = None,
    frame_layout: Literal["tab", "stack"] | None = None,
    frame_ttl_seconds: float | None = None,
    frame_lifetime: Literal["detached", "owned"] = "detached",
    frame_end_action: Literal["hub_remove", "owner", "none"] = "hub_remove",
) -> str:
    """Show or replace your scene scene_id in the Lux window. elements is a list of
    dicts; every element, children included, needs a kind and usually an id; the
    lux:elements skill lists every kind, container, and frame option. title names
    the scene; layout is single, rows, columns, or grid; the frame_* arguments
    place it in a frame, one declaration per frame. Returns "shown:<scene_id>" once
    the Hub accepts the scene, before it is drawn; an invalid scene or frame raises
    a tool error.
    """
    request = RenderRequest.parse(
        {
            "scene_id": scene_id,
            "elements": elements,
            "title": title,
            "layout": layout,
            "frame": {
                "frame_id": frame_id,
                "frame_title": frame_title,
                "size": frame_size,
                "flags": frame_flags,
                "layout": frame_layout,
                "ttl_seconds": frame_ttl_seconds,
                "lifetime": frame_lifetime,
                "end_action": frame_end_action,
            },
        }
    )
    ctx: CommandCtx[SceneOps] = CommandCtx(
        ops=_core.OPERATIONS, identity=_core._identity()
    )
    result = asyncio.run(scene_show_command(ctx, request, scope=_core.scope()))
    return signal(result)


@mcp.tool(name="scene_update")
def update(scene_id: str, patches: list[dict[str, Any]]) -> str:
    """Patch elements of your shown scene scene_id in place. patches is a list; each
    targets an element by id, either {"id": "t1", "set": {"content": "new"}} to change
    fields or {"id": "b1", "remove": true} to delete it; the lux:elements skill has each
    kind's fields. Returns "shown:<scene_id>". An inaccessible scene or an invalid patch
    raises a tool error and the whole batch is rejected, leaving the scene unchanged.
    """
    ctx: CommandCtx[SceneOps] = CommandCtx(
        ops=_core.OPERATIONS, identity=_core._identity()
    )
    result = asyncio.run(
        scene_update_command(
            ctx, scene_id, UpdateRequest.parse(patches), scope=_core.scope()
        )
    )
    return signal(result)


@mcp.tool(name="scene_clear_all")
def clear() -> str:
    """Clear all scenes owned by this session and return "cleared"; use scene_clear to
    clear just one scene.
    """
    ctx: CommandCtx[SceneOps] = CommandCtx(
        ops=_core.OPERATIONS, identity=_core._identity()
    )
    result = asyncio.run(scene_clear_all_command(ctx, scope=_core.scope()))
    return signal(result)


@mcp.tool(name="scene_clear")
def clear_scene(scene_id: str) -> str:
    """Clear your scene scene_id, the local id you gave scene_show, returning "cleared"
    once the Hub removes it. An invalid, unknown, or not-yours id raises a tool error.
    """
    ctx: CommandCtx[SceneOps] = CommandCtx(
        ops=_core.OPERATIONS, identity=_core._identity()
    )
    result = asyncio.run(scene_clear_command(ctx, scene_id, scope=_core.scope()))
    return signal(result)
