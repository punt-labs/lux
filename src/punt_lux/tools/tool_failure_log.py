"""Record an MCP tool's unexpected failure in the Hub's durable log."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from fastmcp.exceptions import (
    DisabledError,
    FastMCPError,
    NotFoundError,
    ToolError,
    ValidationError,
)
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.function_tool import _ToolBodyError

from punt_lux.kernel.logging_config import failure_details
from punt_lux.kernel.peer_text import PeerText

if TYPE_CHECKING:
    import mcp_types as mt
    from fastmcp.tools.base import ToolResult

logger = logging.getLogger(__name__)

# A call FastMCP refuses before any tool runs: the caller's mistake, not a failure.
_CALLER_MISTAKES = (ValidationError, NotFoundError, DisabledError)


class ToolFailureLog(Middleware):
    """Log a failing tool by name and exception type, then let the error through.

    FastMCP logs a failing tool only on its own logger, which never reaches the
    durable sink. It raises a tool's own exception as ``ToolError`` from it, so a
    FastMCP error with a cause is a failure. A ``ToolError`` raised to refuse a call
    has no cause and is not logged; any other FastMCP error is logged as itself.
    Either reaches the caller unchanged. A call FastMCP turns away before any tool
    runs (bad arguments, an unknown or disabled tool) is the caller's mistake and is
    not logged. The exception message stays out of the
    line: it can carry a private id or content. The tool name is the client's text,
    so it is escaped to one line before it is logged. Any other exception another
    middleware raises is logged and raised again as a tool error, so the caller is
    told the call failed.
    """

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        tool = PeerText(context.message.name).logged()
        try:
            return await call_next(context)
        except _CALLER_MISTAKES:
            raise
        except FastMCPError as error:
            # FastMCP's own errors reach the caller with their message intact.
            self._record_fastmcp_error(tool, error)
            raise
        except Exception as failure:
            self._record(tool, failure)
            # Raised as a tool error, the caller is told the call failed; left to
            # escape, the MCP runner logs the traceback and message a second time.
            msg = f"tool {tool} failed"
            raise ToolError(msg) from failure

    @classmethod
    def _record_fastmcp_error(cls, tool: str, error: FastMCPError) -> None:
        """Log ``error`` as its cause, or as itself; a bare ``ToolError`` is silent."""
        cause = error.__cause__
        if isinstance(cause, Exception):
            cls._record(tool, cls._unwrapped(cause))
        elif not isinstance(error, ToolError):
            cls._record(tool, error)

    @staticmethod
    def _unwrapped(cause: Exception) -> Exception:
        """Return what FastMCP's own wrapper exception wraps, else ``cause``.

        FastMCP re-raises a tool body's validation error inside an exception of its
        own, which would hide the error's type and the frame of the tool that raised.
        """
        inner = cause.__cause__
        if isinstance(cause, _ToolBodyError) and isinstance(inner, Exception):
            return inner
        return cause

    @staticmethod
    def _record(tool: str, failure: Exception) -> None:
        logger.error("tool %s failed: %s", tool, failure_details(failure))
