"""The ``/mcp`` request endpoint: resolve the request's contact, then serve."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

from starlette.requests import Request

from punt_lux.hub.session_key import SessionKey
from punt_lux.kernel.claude_process import ClaudeProcess
from punt_lux.kernel.client_host import ClientHost
from punt_lux.kernel.peer_text import PeerText
from punt_lux.tools.server import bind_session, unbind_session
from punt_lux.wire.model.terminal_origin import TerminalOrigin

if TYPE_CHECKING:
    from starlette.types import Receive, Scope, Send

    from punt_lux.hub.mcp_session_manager import LuxSessionManager

__all__ = ["McpAsgiApp"]

logger = logging.getLogger(__name__)


@final
class McpAsgiApp:
    """The ``/mcp`` endpoint: resolve the request's contact, then serve.

    Bind the proposed ``?session_key=`` (or a generated handle), the observed
    socket peer and the declared terminal to the request context. The manager
    retains the contact from initialization for subsequent tool calls and cleanup.
    """

    _manager: LuxSessionManager
    __slots__ = ("_manager",)

    def __new__(cls, manager: LuxSessionManager) -> Self:
        """Bind the streamable-HTTP MCP manager to its ASGI endpoint."""
        self = super().__new__(cls)
        self._manager = manager
        return self

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Serve the MCP request under its session context."""
        request = Request(scope)
        binding = bind_session(
            self._session_key(request),
            ClientHost.of_connection(request),
            TerminalOrigin.from_headers(request.headers),
        )
        try:
            await self._manager.handle_request(scope, receive, send)
        finally:
            unbind_session(binding)

    @staticmethod
    def _session_key(request: Request) -> str:
        """Return the connection id the request claims.

        A declared Claude Code process wins, so the plugin notice connection can
        name the same one; else ?session_key=, else a generated handle.
        """
        if declared := request.headers.get(ClaudeProcess.HEADER):
            try:
                return ClaudeProcess(declared).connection_id
            except ValueError:
                logger.warning(
                    "ignoring a malformed %s header: %s",
                    ClaudeProcess.HEADER,
                    PeerText(declared).logged(),
                )
        return SessionKey.from_request(
            request.query_params.get("session_key", "")
        ).value
