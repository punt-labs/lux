"""Record what a spike process was told: whitelisted variables, never the env."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

WATCHED = ("CLAUDE_CODE_SESSION_ID", "CLAUDE_PID", "CLAUDE_CODE_MCP_SERVER_NAME")
SHELLS = ("sh", "bash", "dash", "zsh")


def _stat(pid: int) -> tuple[str, int]:
    """Return the command name and parent of ``pid``."""
    head, _, tail = Path(f"/proc/{pid}/stat").read_text().rpartition(")")
    return head.partition("(")[2], int(tail.split()[1])


def claude_pid() -> int:
    """Return the nearest ancestor that is not a shell: the Claude Code process."""
    pid = os.getppid()
    while _stat(pid)[0] in SHELLS:
        pid = _stat(pid)[1]
    return pid


def record(log: Path, source: str, **fields: object) -> None:
    """Write one record naming ``source`` and what it saw."""
    env = {name: os.environ[name] for name in WATCHED if name in os.environ}
    entry = {"at": round(time.time(), 2), "source": source, "env": env, **fields}
    with log.open("a") as out:
        out.write(json.dumps(entry) + "\n")
