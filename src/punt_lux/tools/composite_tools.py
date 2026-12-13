"""Convenience MCP tool composed over ``show()``.

``show_table`` is not a new capability — it is a common layout (a filterable
table with drill-down detail) assembled from the same element tree ``show()``
renders. It lives apart from the core display tools so the one-universal-render
surface stays legible. It registers on the shared FastMCP instance and delegates
straight to the operations facade, exactly as the core tools do.
"""

from __future__ import annotations

import asyncio
from typing import Any

from punt_lux.commands import (
    Ctx as CommandCtx,
    SceneOps,
    scene_table as scene_table_command,
)
from punt_lux.tools import tools as _core
from punt_lux.tools._signal import signal
from punt_lux.tools.server import mcp
from punt_lux.wire.operations import (
    FrameSpec,
    RenderTableRequest,
)

__all__ = ["show_table"]

# ``_core.OPERATIONS`` is read at call time, never imported by value: tests
# rebind ``punt_lux.tools.tools.OPERATIONS`` to route a wrapper at an isolated
# store, and a value-import would freeze the production facade past that rebind.


@mcp.tool(name="scene_table")
def show_table(
    scene_id: str,
    columns: list[str],
    rows: list[list[Any]],
    filters: list[dict[str, Any]] | None = None,
    detail: dict[str, Any] | None = None,
    flags: list[str] | None = None,
    key_column: int | str = 0,
    table_id: str | None = None,
    title: str | None = None,
    frame: FrameSpec | None = None,  # None frames the scene by its own id
) -> str:
    """Show a filterable table: columns are headers and rows are lists in column order;
    the Hub composes the search box, combos, grid, and a selection-bound detail
    panel. filters (search or combo controls), detail (a drill-down panel parallel
    to rows), and flags are described in the lux:elements skill. key_column (index
    or name, default 0) is the unique id column; table_id names the table in a
    multi-table scene; title and frame place it. Returns "shown:<scene_id>"; a bad
    table raises a tool error.
    """
    request = RenderTableRequest.parse(
        {
            "scene_id": scene_id,
            "columns": columns,
            "rows": rows,
            "filters": filters,
            "detail": detail,
            "flags": flags,
            "key_column": key_column,
            "table_id": table_id,
            "title": title,
            "frame": frame,
        }
    )
    ctx: CommandCtx[SceneOps] = CommandCtx(
        ops=_core.OPERATIONS, identity=_core._identity()
    )
    result = asyncio.run(scene_table_command(ctx, request, scope=_core.scope()))
    return signal(result)
