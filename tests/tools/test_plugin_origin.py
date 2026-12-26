"""The plugin declares its terminal, and whether tmux stands between."""

from __future__ import annotations

import json
from pathlib import Path

from punt_lux.wire.model.terminal_origin import TerminalOrigin

_MANIFEST = Path(__file__).parents[2] / "plugin/.claude-plugin/plugin.json"


def _headers() -> dict[str, str]:
    manifest = json.loads(_MANIFEST.read_text(encoding="utf-8"))
    headers: dict[str, str] = manifest["mcpServers"]["lux"]["headers"]
    return headers


def test_the_plugin_sends_both_variables_with_empty_defaults() -> None:
    assert _headers() == {
        TerminalOrigin.HEADER: "${LUX_TERM_SESSION:-}",
        TerminalOrigin.TMUX_HEADER: "${TMUX_PANE:-}",
    }


def test_a_host_that_expands_nothing_declares_no_terminal() -> None:
    assert not TerminalOrigin.from_headers(_headers())
