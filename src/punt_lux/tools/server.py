"""Lux MCP server instance and per-session identity.

The ``mcp`` FastMCP instance is the tool registry; ``_session_key`` carries the
calling session's identity so each tool resolves its Hub scope. luxd's transport
leg (:mod:`punt_lux.hub.mcp_transport`) binds the initialized session's key for
each call; absent that binding it stays at the default.
"""

from __future__ import annotations

import logging
from contextvars import ContextVar
from importlib import metadata
from typing import TYPE_CHECKING

from fastmcp import FastMCP

from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.tools.session_binding import SessionBinding
from punt_lux.tools.tool_failure_log import ToolFailureLog
from punt_lux.wire.model.terminal_origin import TerminalOrigin

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.kernel.client_host import ClientHost

logger = logging.getLogger(__name__)


mcp = FastMCP(
    "lux",
    version=metadata.version("punt-lux"),
    instructions=(
        "Lux is a visual output surface. Use these tools to display "
        "text, images, buttons, separators, and interactive elements "
        "(sliders, checkboxes, combos, text inputs, radio buttons, "
        "color pickers) in a window the user can see.\n\n"
        "All lux tool output is pre-formatted plain text using unicode "
        "characters for alignment. Always emit lux output verbatim — "
        "never reformat, never convert to markdown tables, never wrap "
        "in code fences or boxes.\n\n"
        "Layout best practices:\n"
        "- Use group with layout='columns' for side-by-side elements\n"
        "- Use tab_bar to organize multi-view interfaces\n"
        "- Use collapsing_header for progressive disclosure\n"
        "- Use window for floating panels (inspector, detail views)\n"
        "- Nest containers freely: groups inside tabs, windows inside groups\n\n"
        "Common patterns:\n"
        "- Data explorer: use scene_table for filterable tables with detail\n"
        "- Form: input_text + combo + checkbox + button for submission\n"
        "- Custom layout: use scene_show to compose any element tree"
    ),
)

# Registered before RepoGate, so it wraps it and sees what it raises; FastMCP's own
# reference-dereferencing middleware stays outside it.
mcp.add_middleware(ToolFailureLog())

# Per-session identity for hub mode; the stdio path leaves it at "local".
_session_key: ContextVar[str] = ContextVar("session_key", default="local")


# The host the transport observed at session initialization. Unobserved
# on stdio and in-process calls, which have no peer; the row then reads "unknown".
_client_host: ContextVar[ClientHost] = ContextVar("client_host", default=UNOBSERVED)
request_transport: ContextVar[Mapping[str, object] | None] = ContextVar(
    "request_transport", default=None
)


# The terminal the session said it runs in; none on stdio and in-process calls.
_NO_ORIGIN = TerminalOrigin.none()
_origin: ContextVar[TerminalOrigin] = ContextVar("origin", default=_NO_ORIGIN)


def bind_session(
    session_key: str, client_host: ClientHost, origin: TerminalOrigin = _NO_ORIGIN
) -> SessionBinding:
    """Bind the calling context to an MCP session; return the binding to release.

    The transport carries the identity, observed peer and terminal to every tool.
    Release them together with :func:`unbind_session`.
    """
    return SessionBinding(
        _session_key.set(session_key),
        _client_host.set(client_host),
        _origin.set(origin),
    )


def unbind_session(binding: SessionBinding) -> None:
    """Release a session binding created by :func:`bind_session`."""
    binding.release()


def current_session() -> str:
    """Return the MCP session identity bound to the current context."""
    return _session_key.get()


def current_client_host() -> ClientHost:
    """Return the session's observed peer address, if any."""
    return _client_host.get()


def current_origin() -> TerminalOrigin:
    """Return the terminal the session said it runs in, if any."""
    return _origin.get()
