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
from fastmcp.exceptions import AuthorizationError, ResourceError, ToolError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools import function_tool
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
        if context.message.name == "gate_auth":
            msg = "not allowed here"
            raise AuthorizationError(msg)
        return await call_next(context)


def _add_fastmcp_error_tools(server: FastMCP) -> None:
    @server.tool(name="resource_err")
    async def resource_err() -> str:
        msg = "resource says no"
        raise ResourceError(msg)

    @server.tool(name="chained_body")
    async def chained_body() -> str:
        try:
            _Point.model_validate({"x": "nope"})
        except ValueError as exc:
            msg = "wrapped"
            raise ResourceError(msg) from exc
        return "unreachable"


def _server(*failing_names: str) -> FastMCP:
    """A server with the middleware, the fixed tools, and a failing tool per name."""
    server = FastMCP("failing")
    server.add_middleware(ToolFailureLog())
    server.add_middleware(_BrokenGate())
    _add_fastmcp_error_tools(server)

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


def _error_text(name: str) -> str:
    """The text a caller reads when calling ``name`` fails."""

    async def run() -> str:
        async with Client(_server()) as client:
            result = await client.call_tool(name, {}, raise_on_error=False)
            return "".join(getattr(part, "text", "") for part in result.content)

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


@pytest.mark.parametrize(
    ("name", "message"),
    [("resource_err", "resource says no"), ("gate_auth", "not allowed here")],
)
def test_a_fastmcp_error_reaches_the_caller_with_its_message(
    caplog: pytest.LogCaptureFixture, name: str, message: str
) -> None:
    with caplog.at_level(logging.INFO, logger=_LOGGER):
        text = _error_text(name)

    assert message in text
    [record] = _logged(caplog)
    assert record.levelno == logging.ERROR
    assert record.getMessage().startswith(f"tool {name} failed: ")
    assert message not in record.getMessage()


def test_a_bare_resource_error_is_logged_once_as_an_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger=_LOGGER):
        assert _call("resource_err")

    [record] = _logged(caplog)
    assert record.levelno == logging.ERROR
    assert record.getMessage().startswith("tool resource_err failed: ResourceError")


def test_a_body_validation_error_reaches_the_middleware_as_fastmcps_wrapper() -> None:
    seen: list[BaseException] = []

    class Watch(Middleware):
        async def on_call_tool(
            self,
            context: MiddlewareContext[mt.CallToolRequestParams],
            call_next: CallNext[mt.CallToolRequestParams, ToolResult],
        ) -> ToolResult:
            try:
                return await call_next(context)
            except ToolError as error:
                if error.__cause__ is not None:
                    seen.append(error.__cause__)
                raise

    async def run() -> None:
        server = _server()
        server.add_middleware(Watch())
        async with Client(server) as client:
            await client.call_tool("bad_body", {}, raise_on_error=False)

    asyncio.run(run())

    # Looked up by name: the middleware depends on this private FastMCP class, and a
    # release that renames or drops it must fail here, not silently in production.
    body_error = vars(function_tool)["_ToolBodyError"]
    [cause] = seen
    assert isinstance(cause, body_error)


def test_a_fastmcp_error_with_a_cause_is_logged_as_that_cause(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger=_LOGGER):
        assert _call("chained_body")

    [record] = _logged(caplog)
    assert record.getMessage().startswith("tool chained_body failed: ValidationError")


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


_CALLER_MISTAKE_TYPES = {"NotFoundError", "DisabledError", "ValidationError"}
_SRC = Path(__file__).resolve().parents[2] / "src" / "punt_lux"


def _raised_caller_mistakes(source: str) -> list[int]:
    """Lines raising a FastMCP error the log treats as the caller's mistake."""
    tree = ast.parse(source)
    imported = {
        alias.asname or alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == "fastmcp.exceptions"
        for alias in node.names
        if alias.name in _CALLER_MISTAKE_TYPES
    }
    raised = (
        (node, node.exc.func if isinstance(node.exc, ast.Call) else node.exc)
        for node in ast.walk(tree)
        if isinstance(node, ast.Raise)
    )
    return [
        node.lineno
        for node, exc in raised
        if isinstance(exc, ast.Name) and exc.id in imported
    ]


def test_no_lux_code_raises_what_the_failure_log_treats_as_a_caller_mistake() -> None:
    raising = {
        str(path.relative_to(_SRC)): lines
        for path in sorted(_SRC.rglob("*.py"))
        if (lines := _raised_caller_mistakes(path.read_text()))
    }

    assert raising == {}


def test_the_caller_mistake_check_can_fail() -> None:
    planted = "from fastmcp.exceptions import NotFoundError\nraise NotFoundError('x')\n"
    other = "from lux.errors import NotFoundError\nraise NotFoundError('x')\n"

    assert _raised_caller_mistakes(planted) == [2]
    assert _raised_caller_mistakes(other) == []
