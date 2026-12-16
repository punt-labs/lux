"""A tool failure reaches the durable log; an expected tool error does not.

FastMCP logs a failing tool only on its own ``fastmcp`` logger, which does not
propagate to the Hub's durable sink. The middleware records the failure on a lux
logger, naming the tool and the exception type and never the exception message.
"""

from __future__ import annotations

import ast
import asyncio
import logging
from pathlib import Path
from typing import TYPE_CHECKING

from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from punt_lux.tools import repo_tools
from punt_lux.tools.repo_gate import RepoGate
from punt_lux.tools.server import mcp
from punt_lux.tools.tool_failure_log import ToolFailureLog

if TYPE_CHECKING:
    import pytest

_LOGGER = "punt_lux.tools.tool_failure_log"
_TOOLS = Path(__file__).resolve().parents[2] / "src" / "punt_lux" / "tools"


def _server() -> FastMCP:
    server = FastMCP("failing")
    server.add_middleware(ToolFailureLog())

    @server.tool(name="boom")
    async def boom() -> str:
        msg = "secret MARKER"
        raise RuntimeError(msg)

    @server.tool(name="refuse")
    async def refuse() -> str:
        msg = "expected refusal"
        raise ToolError(msg)

    @server.tool(name="fine")
    async def fine() -> str:
        return "ok"

    return server


def _call(name: str) -> bool:
    """Call tool ``name`` on a fresh server; whether the caller got an error."""

    async def run() -> bool:
        async with Client(_server()) as client:
            result = await client.call_tool(name, {}, raise_on_error=False)
            return bool(result.is_error)

    return asyncio.run(run())


def _logged(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == _LOGGER]


def test_a_failing_tool_is_logged_with_its_name_and_exception_type(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger=_LOGGER):
        _call("boom")

    [record] = _logged(caplog)
    assert record.levelno == logging.ERROR
    assert record.getMessage().startswith("tool boom failed: RuntimeError")


def test_the_log_line_leaves_the_exception_message_out(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger=_LOGGER):
        _call("boom")

    assert all("secret MARKER" not in r.getMessage() for r in _logged(caplog))
    assert all(r.exc_info is None for r in _logged(caplog))


def test_the_caller_still_gets_the_tool_error() -> None:
    assert _call("boom")


def test_an_expected_tool_error_is_not_logged_as_a_failure(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger=_LOGGER):
        got_error = _call("refuse")

    assert got_error
    assert _logged(caplog) == []


def test_a_tool_that_succeeds_logs_nothing(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger=_LOGGER):
        assert not _call("fine")

    assert _logged(caplog) == []


def test_the_lux_server_logs_failures_outside_its_repo_gate() -> None:
    assert repo_tools.mcp is mcp  # importing repo_tools registers the gate
    kinds = [type(middleware) for middleware in mcp.middleware]

    assert kinds.index(ToolFailureLog) < kinds.index(RepoGate)


def _chained_tool_errors(source: str) -> list[int]:
    """Lines raising ``ToolError`` with a cause, which would read as a failure."""
    return [
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Raise)
        and node.cause is not None
        and not (isinstance(node.cause, ast.Constant) and node.cause.value is None)
        and isinstance(node.exc, ast.Call)
        and isinstance(node.exc.func, ast.Name)
        and node.exc.func.id == "ToolError"
    ]


def test_no_tool_raises_an_expected_error_with_a_cause() -> None:
    chained = {
        path.name: lines
        for path in sorted(_TOOLS.glob("*.py"))
        if (lines := _chained_tool_errors(path.read_text()))
    }

    assert chained == {}


def test_the_chained_error_check_can_fail() -> None:
    source = "raise ToolError(str(exc)) from exc\n"

    assert _chained_tool_errors(source) == [1]
    assert _chained_tool_errors("raise ToolError('x') from None\n") == []
    assert _chained_tool_errors("raise ToolError('x')\n") == []
