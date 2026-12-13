"""Every MCP tool sends its author's docstring whole: one paragraph, 500 characters."""

from __future__ import annotations

import asyncio
import inspect

import pytest
from fastmcp.tools.function_tool import FunctionTool

from punt_lux.tools import mcp

MAX_DESCRIPTION = 500


def _tools() -> list[FunctionTool]:
    tools = asyncio.run(mcp.list_tools())
    assert tools, "the server registered no tools"
    assert all(isinstance(tool, FunctionTool) for tool in tools)
    return [tool for tool in tools if isinstance(tool, FunctionTool)]


@pytest.mark.parametrize("tool", _tools(), ids=lambda tool: tool.name)
def test_description_is_the_docstring_whole(tool: FunctionTool) -> None:
    assert tool.description == inspect.getdoc(tool.fn)


@pytest.mark.parametrize("tool", _tools(), ids=lambda tool: tool.name)
def test_description_is_one_paragraph(tool: FunctionTool) -> None:
    assert "\n\n" not in (tool.description or "")


@pytest.mark.parametrize("tool", _tools(), ids=lambda tool: tool.name)
def test_description_fits_the_ceiling(tool: FunctionTool) -> None:
    assert len(tool.description or "") <= MAX_DESCRIPTION


# scene_show describes its frame_* arguments as one group ("the frame_*
# arguments"), so they are not each named.
COLLECTIVELY_DESCRIBED = {
    "scene_show": {
        "frame_id",
        "frame_title",
        "frame_size",
        "frame_flags",
        "frame_layout",
        "frame_ttl_seconds",
        "frame_lifetime",
        "frame_end_action",
    },
}


def _named_parameters() -> list[tuple[str, str]]:
    return [
        (tool.name, name)
        for tool in _tools()
        for name in tool.parameters.get("properties", {})
        if name not in COLLECTIVELY_DESCRIBED.get(tool.name, set())
    ]


@pytest.mark.parametrize(
    ("tool_name", "parameter"),
    _named_parameters(),
    ids=[f"{tool}:{name}" for tool, name in _named_parameters()],
)
def test_description_names_every_parameter(tool_name: str, parameter: str) -> None:
    tool = next(tool for tool in _tools() if tool.name == tool_name)
    assert parameter in (tool.description or "")
