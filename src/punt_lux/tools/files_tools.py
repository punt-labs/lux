"""The MCP tool that opens a path in the Files window."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from punt_lux.commands import Ctx as CommandCtx
from punt_lux.commands.files_open import files_open as open_command
from punt_lux.tools import tools as _core
from punt_lux.tools._signal import signal
from punt_lux.tools.server import mcp
from punt_lux.tools.tools import scope
from punt_lux.wire.operations.files_requests import OpenFilesRequest

if TYPE_CHECKING:
    from punt_lux.wire.ops.files import FilesOps

__all__ = ["files_open"]


class FilesTools:
    """The Files tool, a parse-call-format adapter over the facade."""

    @staticmethod
    def open(path: str) -> str:
        """Show the user a folder or file of this machine in the Lux Files window:
        a tree of the folder beside a preview. path is a full path, or one starting
        with ~; path:12 shows that line, and a markdown file may end in #heading,
        its GitHub slug. A git checkout opens whole with the file selected; the
        folder stays on the menu until the user removes it. Call session_identify
        first. Returns what was shown. Errors: unidentified session, path missing,
        unreadable or in the home folder, or Files not running.
        """
        ctx: CommandCtx[FilesOps] = CommandCtx(
            ops=_core.OPERATIONS, identity=_core._identity()
        )
        request = OpenFilesRequest.parse(path)
        return signal(asyncio.run(open_command(ctx, request, scope=scope())))


files_open = mcp.tool(name="files_open")(FilesTools.open)
