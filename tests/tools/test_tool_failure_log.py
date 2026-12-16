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

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from pydantic import BaseModel

from punt_lux.tools import repo_tools
from punt_lux.tools.repo_gate import RepoGate
from punt_lux.tools.server import mcp
from punt_lux.tools.tool_failure_log import ToolFailureLog

if TYPE_CHECKING:
    import mcp_types as mt
    from fastmcp.tools.base import ToolResult

_LOGGER = "punt_lux.tools.tool_failure_log"
_TOOLS = Path(__file__).resolve().parents[2] / "src" / "punt_lux" / "tools"


class _Point(BaseModel):
    x: int


class _BrokenGate(Middleware):
    """Middleware inside the log that fails before any tool runs."""

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        if context.message.name == "gate_boom":
            msg = "gate secret MARKER"
            raise RuntimeError(msg)
        return await call_next(context)


def _server(*failing_names: str) -> FastMCP:
    """A server with the middleware, the fixed tools, and a failing tool per name."""
    server = FastMCP("failing")
    server.add_middleware(ToolFailureLog())
    server.add_middleware(_BrokenGate())

    for failing in failing_names:

        async def fails() -> str:
            msg = "secret MARKER"
            raise RuntimeError(msg)

        server.tool(fails, name=failing)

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

    @server.tool(name="bad_body")
    async def bad_body() -> str:
        _Point.model_validate({"x": "nope"})
        return "unreachable"

    @server.tool(name="typed")
    async def typed(n: int) -> str:
        return str(n)

    return server


def _call(
    name: str,
    arguments: dict[str, object] | None = None,
    *,
    failing_names: tuple[str, ...] = (),
) -> bool:
    """Call ``name`` on a fresh server, even if no tool has it.

    Returns whether the caller got an error.
    """

    async def run() -> bool:
        async with Client(_server(*failing_names)) as client:
            result = await client.call_tool(name, arguments or {}, raise_on_error=False)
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

    [record] = _logged(caplog)
    assert "secret MARKER" not in record.getMessage()
    assert record.exc_info is None


def test_a_client_chosen_name_cannot_forge_a_log_line(
    caplog: pytest.LogCaptureFixture,
) -> None:
    forged = "boom\nERROR forged line\x1b[31m\u202e"

    with caplog.at_level(logging.INFO, logger=_LOGGER):
        assert _call(forged, failing_names=(forged,))

    [record] = _logged(caplog)
    message = record.getMessage()
    assert "forged line" in message
    assert len(message.splitlines()) == 1
    assert all(char.isprintable() for char in message)


def test_a_tool_body_validation_error_is_logged_as_the_error_it_is(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger=_LOGGER):
        assert _call("bad_body")

    [record] = _logged(caplog)
    message = record.getMessage()
    assert message.startswith("tool bad_body failed: ValidationError")
    assert "bad_body:" in message


def test_a_middleware_failure_is_logged_once_and_the_caller_gets_a_tool_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO):
        assert _call("gate_boom")

    [record] = _logged(caplog)
    assert record.getMessage().startswith("tool gate_boom failed: RuntimeError")
    assert "gate secret MARKER" not in caplog.text


def test_the_caller_still_gets_the_tool_error() -> None:
    assert _call("boom")


def test_an_expected_tool_error_is_not_logged_as_a_failure(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger=_LOGGER):
        got_error = _call("refuse")

    assert got_error
    assert _logged(caplog) == []


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("typed", {"n": "not-an-int"}),
        ("typed", {}),
        ("no_such_tool", {}),
    ],
    ids=["bad argument", "missing argument", "unknown tool"],
)
def test_a_caller_mistake_is_not_logged_as_a_tool_failure(
    caplog: pytest.LogCaptureFixture, name: str, arguments: dict[str, object]
) -> None:
    with caplog.at_level(logging.INFO, logger=_LOGGER):
        got_error = _call(name, arguments)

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
        # The middleware itself re-raises as a tool error, after logging.
        if path.name != "tool_failure_log.py"
        if (lines := _chained_tool_errors(path.read_text()))
    }

    assert chained == {}


def test_the_chained_error_check_can_fail() -> None:
    source = "raise ToolError(str(exc)) from exc\n"

    assert _chained_tool_errors(source) == [1]
    assert _chained_tool_errors("raise ToolError('x') from None\n") == []
    assert _chained_tool_errors("raise ToolError('x')\n") == []
