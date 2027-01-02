"""Show what Claude Code does when a plugin's ``headersHelper`` goes wrong.

Usage: ``helper_failures.py <empty work dir> <port> [case ...]``. Each case gets
its own session and throwaway plugin. The helper command is written with
``${CLAUDE_PLUGIN_ROOT}``, so a header arriving also proves it expands.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from http_server import Handler, serve
from pane import Pane, Rig

HEADER = '{"X-Spike-Claude": "ran"}'

# Each body is the helper script; ``None`` leaves the script out.
CASES: dict[str, str | None] = {
    "ok": f"printf '%s' '{HEADER}'\n",
    "exit1": "exit 1\n",
    "hang": "exec sleep 120\n",
    "missing": None,
    "empty": "exit 0\n",
    "junk": "echo not json\n",
}


def write_plugin(rig: Rig, port: int, body: str | None) -> None:
    """Write a plugin with one HTTP tool server behind the helper."""
    plugin = rig.work / "plugin"
    for path in (plugin / ".claude-plugin", plugin / "hooks", rig.work / "checkout"):
        path.mkdir(parents=True, exist_ok=True)
    if body is not None:
        (plugin / "hooks" / "helper.sh").write_text(f"#!/bin/sh\n{body}")
    probe = {
        "type": "http",
        "url": f"http://127.0.0.1:{port}/mcp",
        "headersHelper": 'sh "${CLAUDE_PLUGIN_ROOT}/hooks/helper.sh"',
    }
    manifest = {
        "name": "claude-wake",
        "version": "0.0.1",
        "mcpServers": {"probe": probe},
    }
    (plugin / ".claude-plugin" / "plugin.json").write_text(json.dumps(manifest))


def run_case(work: Path, port: int, name: str) -> str:
    """Start one session, call the tool once and say what the server saw."""
    rig = Rig(work / name, f"claude-helper-{port}")
    write_plugin(rig, port, CASES[name])
    Handler.sessions.clear()
    server = serve(port, rig.log)
    began = time.monotonic()
    try:
        pane = Pane(rig, name)
        pane.start()
        ready = time.monotonic() - began
        pane.ask()
    except SystemExit as failure:
        return f"{name}: FAILED\n{failure}"
    finally:
        rig.tmux("kill-server")
        server.shutdown()
        server.server_close()
    listed = [e for e in rig.entries() if e.get("method") == "tools/list"]
    headers = listed[0].get("headers")
    sent = isinstance(headers, dict) and headers.get("x-spike-claude") == "ran"
    return (
        f"{name}: tool call succeeded; tools listed after {ready:.0f}s; "
        f"helper header sent: {sent}"
    )


def main(work: Path, port: int, names: list[str]) -> None:
    """Run the named cases with no inherited Claude identity."""
    for name in [n for n in os.environ if n.startswith("CLAUDE")]:
        del os.environ[name]
    for name in names or list(CASES):
        sys.stdout.write(run_case(work.resolve(), port, name) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main(Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3:])
