"""The MCP server reports lux's version, not the framework's."""

from __future__ import annotations

from importlib import metadata

from punt_lux.tools import mcp


def test_server_version_is_the_package_version() -> None:
    assert mcp.version == metadata.version("punt-lux")
