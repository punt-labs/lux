"""Every MCP tool the plugin's commands and skills name is a registered tool."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest

from punt_lux.tools import mcp

PLUGIN = Path(__file__).resolve().parents[2] / "plugin"
# plugin/hooks is excluded: its scripts are owned by a separate change.
SOURCES = sorted([*PLUGIN.glob("commands/**/*.md"), *PLUGIN.glob("skills/**/*.md")])
NAMED = re.compile(r"mcp__plugin_lux(?:-dev)?_lux__([a-z_]+)")


def _registered() -> set[str]:
    return {tool.name for tool in asyncio.run(mcp.list_tools())}


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: str(p.relative_to(PLUGIN)))
def test_named_tools_are_registered(path: Path) -> None:
    named = set(NAMED.findall(path.read_text()))
    assert named <= _registered(), sorted(named - _registered())
