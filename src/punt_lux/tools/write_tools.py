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


@mcp.tool(name="session_identify")
def identify(
    kind: str,
    name: str,
    repo: str | None = None,
    agent: str | None = None,
    host: str | None = None,
) -> str:
    """Declare who this session is so the Hub attributes the UI it installs.

    ``kind`` is one of "mcp-session", "cli", or "app"; ``name`` is the label
    introspection shows for you; ``repo`` is the absolute path of your project
    (omit when headless); ``agent`` is your persona handle when you are an agent;
    ``host`` is the machine you run on. Omit ``host`` and the Hub records the
    address your connection arrived from; a caller reaching the Hub through a
    tunnel appears as the tunnel's end, so declare ``host`` to be told apart.

    Returns:
        ``"identified:<name>"`` on success.

    Raises:
        ToolError: If the identity declaration is rejected.
    """
    ctx: CommandCtx[SessionOps] = CommandCtx(
        ops=_core.OPERATIONS, identity=_core._identity()
    )
    declaration: dict[str, object] = {
        "kind": kind,
        "name": name,
        "repo": repo,
        "agent": agent,
    }
    # No declared host and no observed peer (in-process, stdio) leaves the
    # identity model's own default: the machine the Hub runs on.
    if host is not None:
        declaration["host"] = host
    elif observed_host := current_client_host().address:
        declaration["host"] = observed_host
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
    r"""Display a scene in the Lux window.

    Create or replace the caller's scene under the same ``scene_id``.
    Each element is a dict with a ``kind`` field (defaults to "text").

    Display elements:
      Text:         {"kind": "text", "id": "t1", "content": "Hello",
                     "color": "#FF3333", "style": "heading"}
      Button:       {"kind": "button", "id": "b1", "label": "Click me"}
      Image:        {"kind": "image", "id": "i1", "path": "/path/to/img.png"}
      Separator:    {"kind": "separator"}

    Interactive elements (change state in the displayed scene):
      Slider:       {"kind": "slider", "id": "sl1", "label": "Vol"}
      Checkbox:     {"kind": "checkbox", "id": "cb1", "label": "On"}
      Combo:        {"kind": "combo", "id": "co1", "items": ["A","B"]}
      Input text:   {"kind": "input_text", "id": "it1", "label": "Name"}
      Radio:        {"kind": "radio", "id": "r1", "items": ["A","B"]}
      Color picker: {"kind": "color_picker", "id": "cp1", "label": "Bg"}

    List elements:
      Selectable:   {"kind": "selectable", "id": "s1", "label": "Item"}
      Tree:         {"kind": "tree", "id": "tr1", "label": "Files",
                     "nodes": [{"label": "src", "children": [
                       {"label": "main.py"}]}]}

    Data elements:
      Table:        {"kind": "table", "id": "tbl1",
                     "columns": ["Name", "Score"],
                     "rows": [["Alice", 95], ["Bob", 87]],
                     "flags": ["borders", "row_bg"]}
      Plot:         {"kind": "plot", "id": "p1", "title": "Trend",
                     "x_label": "Time", "y_label": "Value",
                     "series": [{"label": "y", "type": "line",
                       "x": [1,2,3], "y": [10,20,15]}]}

    Status elements:
      Progress:     {"kind": "progress", "id": "pg1", "fraction": 0.73}
      Spinner:      {"kind": "spinner", "id": "sp1", "label": "Loading..."}

    Rich text:
      Markdown:     {"kind": "markdown", "id": "md1", "content": "# Title\n**bold**"}

    Canvas element:
      Draw:         {"kind": "draw", "id": "d1", "commands": [...]}

    Layout containers (nest other elements as children):
      Group:        {"kind": "group", "id": "g1", "layout": "columns",
                     "children": [{"kind": "text", ...}, ...]}
      Tab bar:      {"kind": "tab_bar", "id": "tb1",
                     "tabs": [{"label": "Tab 1", "children": [...]}, ...]}
      Collapsing:   {"kind": "collapsing_header", "id": "ch1", "label": "Details",
                     "default_open": true, "children": [...]}
      Window:       {"kind": "window", "id": "w1", "title": "Panel", "x": 50,
                     "y": 50, "width": 300, "height": 200, "children": [...]}

    All elements with an id support an optional ``"tooltip"`` (shown on hover).

    Frame sizing:
      frame_size:  [width, height] in pixels — initial size hint (first use only).
      frame_flags: ImGui window flag keys, each true/false — no_resize, no_collapse,
        auto_resize, no_title_bar, no_background, no_scrollbar.
      frame_layout: how multiple scenes share the frame — "tab" (one at a time via a
        tab bar, default) or "stack" (stacked with collapsing headers).
      frame_ttl_seconds: positive lifetime after which the Hub removes the frame and
        its scenes, unless a re-show refreshes it; omit for a frame that never expires.

    Frame ending (one declaration per frame, fixed by its first show; a show into a
    frame that declared differently is rejected, naming both declarations):
      frame_lifetime: "detached" (default) or "owned". An owned show requires the
        calling connection to hold a listen leg and is refused as push_required
        without one.
      frame_end_action: what the frame's close button does: "hub_remove" (default),
        "owner" or "none". "owner" requires frame_lifetime "owned". The button
        removes the frame's content for every value except "none", which draws no
        button; for "owner" the Hub logs that the declared action was "owner".

    Returns:
        ``"shown:<scene_id>"`` when the Hub accepts the scene, before it is drawn.

    Raises:
        ToolError: If the scene or frame request is invalid or the write is denied.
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
    """Update elements in the current scene without replacing everything.

    Each patch targets an element by id and can set fields or remove it:
      {"id": "t1", "set": {"content": "Updated text"}}  or  {"id": "b1", "remove": true}

    Returns:
        ``"shown:<scene_id>"`` when the Hub accepts the update.

    Raises:
        ToolError: If the scene is inaccessible or a patch is invalid.
            A rejected batch does not change the scene.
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
    """Clear all scenes owned by this session.

    Returns ``"cleared"``. Use ``scene_clear`` to clear just one scene.
    """
    ctx: CommandCtx[SceneOps] = CommandCtx(
        ops=_core.OPERATIONS, identity=_core._identity()
    )
    result = asyncio.run(scene_clear_all_command(ctx, scope=_core.scope()))
    return signal(result)


@mcp.tool(name="scene_clear")
def clear_scene(scene_id: str) -> str:
    """Clear a scene using the local ID supplied to ``scene_show``.

    Returns:
        ``"cleared"`` when the Hub removes the scene.

    Raises:
        ToolError: If the scene ID is invalid, unknown, or not owned by this session.
    """
    ctx: CommandCtx[SceneOps] = CommandCtx(
        ops=_core.OPERATIONS, identity=_core._identity()
    )
    result = asyncio.run(scene_clear_command(ctx, scene_id, scope=_core.scope()))
    return signal(result)
