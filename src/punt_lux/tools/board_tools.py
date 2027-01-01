"""MCP adapters for local Room blackboards."""

from __future__ import annotations

from fastmcp.exceptions import ToolError

from punt_lux.tools import tools as _core
from punt_lux.tools.server import mcp
from punt_lux.wire.operations.board import BoardPost, LocalBoard
from punt_lux.wire.operations.common import OpError


class BoardTools:
    """Render the same JSON receipts as the CLI."""

    @staticmethod
    def read() -> str:
        """Read local rows in your current Room, ordered by time and ID."""
        return BoardTools._render(_core.OPERATIONS.board.read(scope=_core.scope()))

    @staticmethod
    def append(post: BoardPost) -> str:
        """Append a local immutable row. Reuse request_id only for identical retries.

        Link corrections and proposed fixes to the original entry via parent_id.
        """
        return BoardTools._render(
            _core.OPERATIONS.board.append(post, scope=_core.scope())
        )

    @staticmethod
    def _render(result: LocalBoard | OpError) -> str:
        if isinstance(result, OpError):
            raise ToolError(result.reason)
        return result.render()


board_read = mcp.tool(name="board_read")(BoardTools.read)
board_append = mcp.tool(name="board_append")(BoardTools.append)
