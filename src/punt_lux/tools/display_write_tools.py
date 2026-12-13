"""The state-changing MCP tools for display and menu configuration."""

from __future__ import annotations

import asyncio
from typing import Any

from punt_lux.commands import (
    Ctx as CommandCtx,
    MenuOps,
    menu_set as menu_set_command,
)
from punt_lux.tools import tools as _core
from punt_lux.tools._signal import signal
from punt_lux.tools.server import mcp
from punt_lux.wire.operations import SetMenuRequest

__all__ = ["set_menu"]


@mcp.tool(name="menu_set")
def set_menu(menus: list[dict[str, Any]]) -> str:
    """Set your session's menu bar. menus is a list of {"label": "Tools", "items":
    [{"label": "Run", "id": "run", "frame_id": "dash"}, {"label": "---"}]}; a "---"
    label is a separator, and an item's optional frame_id raises that frame (one you
    showed with frame_id) as well as reporting the click. A click reaches your inbox
    as {"menu": ..., "item": "<id>"}; read it with topic_recv. Identify first;
    sessions' bars never clobber, and yours leaves with your session.
    """
    ctx: CommandCtx[MenuOps] = CommandCtx(
        ops=_core.OPERATIONS, identity=_core._identity()
    )
    result = asyncio.run(
        menu_set_command(ctx, SetMenuRequest.parse(menus), scope=_core.scope())
    )
    return signal(result)
