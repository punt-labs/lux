"""Prove how a notice connection pairs with its tool session, on real Claude Code.

Usage: ``run.py <empty work dir> <port>``. The sessions load no user settings
and only a throwaway plugin, so nothing reaches the operator's own Lux.
"""

from __future__ import annotations

import json
import os
import shlex
import sys
import time
from pathlib import Path

from http_server import Handler, serve
from pane import Pane, Rig

HERE = Path(__file__).resolve().parent


def script(*parts: str) -> str:
    """Return a shell command running one spike script."""
    return shlex.join((sys.executable, str(HERE / parts[0]), *parts[1:]))


def write_plugin(rig: Rig, port: int) -> None:
    """Write the throwaway plugin: an HTTP tool server and a stdio channel."""
    plugin, clicks = rig.work / "plugin", rig.work / "clicks"
    for path in (
        clicks,
        plugin / ".claude-plugin",
        plugin / "hooks",
        rig.work / "checkout",
    ):
        path.mkdir(parents=True, exist_ok=True)
    launch = script("notify_server.py", str(rig.log), str(clicks))
    manifest = {
        "name": "claude-wake",
        "version": "0.0.1",
        "mcpServers": {
            "probe": {
                "type": "http",
                "url": f"http://127.0.0.1:{port}/mcp",
                "headers": {
                    "X-Spike-Env-Session": "${CLAUDE_CODE_SESSION_ID:-unset}",
                    "X-Spike-Env-Pid": "${CLAUDE_PID:-unset}",
                },
                "headersHelper": script("side.py", "helper", str(rig.log)),
            },
            "notices": {"command": "sh", "args": ["-c", f'exec {launch} "$PPID"']},
        },
    }
    hook = [{"type": "command", "command": script("side.py", "hook", str(rig.log))}]
    hooks = {"SessionStart": [{"hooks": hook}], "PostToolUse": [{"hooks": hook}]}
    (plugin / ".claude-plugin" / "plugin.json").write_text(json.dumps(manifest))
    (plugin / "hooks" / "hooks.json").write_text(json.dumps({"hooks": hooks}))


def scenario(rig: Rig, port: int) -> None:
    """Two sessions in one checkout, /clear, a server restart and --resume."""
    server = serve(port, rig.log)
    rig.step("A starts, calls the tool, is clicked while idle")
    a = Pane(rig, "a")
    a.start()
    a.ask()
    first = next(e["session_id"] for e in rig.entries() if e.get("source") == "hook")
    a.click()
    rig.step("B starts in the same checkout and is clicked")
    b = Pane(rig, "b")
    b.start()
    b.ask()
    b.click()
    rig.step("A runs /clear, calls the tool, is clicked")
    a.submit("/clear")
    a.wait(lambda: rig.count("how", "clear") > 0, "SessionStart after /clear")
    time.sleep(5)
    a.ask()
    a.click()
    rig.step("the HTTP server restarts and forgets every session")
    server.shutdown()
    server.server_close()
    Handler.sessions.clear()
    server = serve(port, rig.log)
    a.click()
    rig.step("B exits; C resumes A's first conversation and is clicked")
    rig.tmux("kill-session", "-t", "b")
    c = Pane(rig, "c", f"--resume={first}")
    c.start()
    c.ask()
    c.click()
    server.shutdown()


def main(work: Path, port: int) -> None:
    """Run the scenario with no inherited Claude identity."""
    for name in [n for n in os.environ if n.startswith("CLAUDE")]:
        del os.environ[name]
    rig = Rig(work.resolve(), f"claude-wake-{port}")
    write_plugin(rig, port)
    try:
        scenario(rig, port)
    finally:
        rig.tmux("kill-server")


if __name__ == "__main__":
    main(Path(sys.argv[1]), int(sys.argv[2]))
