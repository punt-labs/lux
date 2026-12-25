"""MCP tools for the programs a Lux terminal can start."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from punt_lux.commands import Ctx as CommandCtx
from punt_lux.commands.terminal_launcher_add import terminal_launcher_add as add_command
from punt_lux.commands.terminal_launcher_ls import terminal_launcher_ls as ls_command
from punt_lux.commands.terminal_launcher_remove import (
    terminal_launcher_remove as remove_command,
)
from punt_lux.tools import tools as _core
from punt_lux.tools._signal import signal
from punt_lux.tools.server import mcp
from punt_lux.tools.tools import scope
from punt_lux.wire.operations.launcher_requests import (
    AddLauncherRequest,
    ListLaunchersRequest,
    RemoveLauncherRequest,
)

if TYPE_CHECKING:
    from punt_lux.wire.ops.launchers import LauncherOps

__all__ = [
    "terminal_launcher_add",
    "terminal_launcher_ls",
    "terminal_launcher_remove",
]


class LauncherTools:
    """The launcher tools, each a parse-call-format adapter over the facade."""

    @staticmethod
    def _ctx() -> CommandCtx[LauncherOps]:
        return CommandCtx(ops=_core.OPERATIONS, identity=_core._identity())

    @staticmethod
    def add(name: str, command: str, cwd: str = "", host: str | None = None) -> str:
        """Add a program to the Lux Terminals menu until the terminal daemon stops.
        name is the menu label, command a shell command line, cwd its directory (a
        full path or one starting with ~, default home), host the machine (default
        this one). Starts nothing. Returns the terminals.toml table that keeps it. A
        tool error says why it was refused, for instance that the user has not set
        allow_runtime_launchers = true.
        """
        request = AddLauncherRequest.parse(name, command, cwd, host)
        result = asyncio.run(add_command(LauncherTools._ctx(), request, scope=scope()))
        return signal(result)

    @staticmethod
    def ls(host: str | None = None) -> str:
        """List the programs a Lux terminal can start on host (default this
        machine): one name per line, "(added)" marking those added at runtime, then
        the terminals.toml path and any problems in it. A tool error says why, for
        instance that the terminal daemon is not running and how to start it.
        """
        request = ListLaunchersRequest.parse(host)
        result = asyncio.run(ls_command(LauncherTools._ctx(), request, scope=scope()))
        return signal(result)

    @staticmethod
    def remove(name: str, host: str | None = None) -> str:
        """Remove a program added with terminal_launcher_add from the Lux Terminals
        menu. name is its menu label, host the machine (default this one). Returns
        "removed <name>". A tool error says why it was refused: one listed in
        terminals.toml is removed by editing that file.
        """
        request = RemoveLauncherRequest.parse(name, host)
        result = asyncio.run(
            remove_command(LauncherTools._ctx(), request, scope=scope())
        )
        return signal(result)


terminal_launcher_add = mcp.tool(name="terminal_launcher_add")(LauncherTools.add)
terminal_launcher_ls = mcp.tool(name="terminal_launcher_ls")(LauncherTools.ls)
terminal_launcher_remove = mcp.tool(name="terminal_launcher_remove")(
    LauncherTools.remove
)
