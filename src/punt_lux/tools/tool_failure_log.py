"""Record an MCP tool's unexpected failure in the Hub's durable log."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext

from punt_lux.kernel.logging_config import failure_details

if TYPE_CHECKING:
    import mcp_types as mt
    from fastmcp.tools.base import ToolResult

logger = logging.getLogger(__name__)


class ToolFailureLog(Middleware):
    """Log a failing tool by name and exception type, then let the error through.

    FastMCP logs a failing tool only on its own logger, which never reaches the
    durable sink. It wraps every unexpected exception as ``ToolError`` raised from
    it, so a ``ToolError`` with a cause is a failure; one a tool raised to refuse
    a call has no cause and is not logged. The exception message stays out of the
    line: it can carry a private id or content.
    """

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        try:
            return await call_next(context)
        except ToolError as refusal:
            cause = refusal.__cause__
            if isinstance(cause, Exception):
                self._record(context.message.name, cause)
            raise
        except Exception as failure:
            self._record(context.message.name, failure)
            raise

    @staticmethod
    def _record(tool: str, failure: Exception) -> None:
        logger.error("tool %s failed: %s", tool, failure_details(failure))
