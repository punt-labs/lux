"""Lux MCP server — expose display tools to AI agents.

Every tool is a thin adapter over the ``Operations`` facade (render, settings,
introspection, ``identify``, pub/sub); luxd serves them over streamable-HTTP ``/mcp``.
"""

# isort: skip_file
# ORDER MATTERS: server.py creates the FastMCP `mcp` instance; tools.py builds
# OPERATIONS; the tool modules register @mcp.tool() at import time.

from __future__ import annotations

from punt_lux.tools.repo_tools import mcp

from punt_lux.tools.read_tools import (
    get_display_info,
    inspect_scene,
    list_clients,
    room_status,
    list_errors,
    list_menus,
    list_recent_events,
    list_scenes,
    ping,
    screenshot,
)

from punt_lux.tools.write_tools import clear, clear_scene, identify, show, update
from punt_lux.tools.display_write_tools import set_menu
from punt_lux.tools.frame_tools import frame_end, frame_remove, show_outcome
from punt_lux.tools.composite_tools import show_table
from punt_lux.tools.board_tools import board_append, board_read
from punt_lux.tools.files_tools import files_open
from punt_lux.tools.service_tools import service_ls, service_register
from punt_lux.tools.launcher_tools import (
    terminal_launcher_add,
    terminal_launcher_ls,
    terminal_launcher_remove,
)
from punt_lux.tools.subscribe_tools import (
    pending_callbacks,
    publish,
    recv,
    register_callback,
    unregister_callback,
    subscribe,
    unsubscribe,
)

__all__ = [
    "board_append",
    "board_read",
    "clear",
    "clear_scene",
    "files_open",
    "frame_end",
    "frame_remove",
    "get_display_info",
    "identify",
    "inspect_scene",
    "list_clients",
    "list_errors",
    "list_menus",
    "list_recent_events",
    "list_scenes",
    "mcp",
    "pending_callbacks",
    "ping",
    "publish",
    "recv",
    "register_callback",
    "room_status",
    "screenshot",
    "service_ls",
    "service_register",
    "set_menu",
    "show",
    "show_outcome",
    "show_table",
    "subscribe",
    "terminal_launcher_add",
    "terminal_launcher_ls",
    "terminal_launcher_remove",
    "unregister_callback",
    "unsubscribe",
    "update",
]
