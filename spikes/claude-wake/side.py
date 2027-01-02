"""The two side channels: ``headersHelper`` and the SessionStart/PostToolUse hook."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from record import claude_pid, record


def main(role: str, log: Path) -> None:
    """Record what this side channel is told; answer as the helper must."""
    if role == "helper":
        record(log, "headers-helper", claude=claude_pid())
        sys.stdout.write(json.dumps({"X-Spike-Claude": str(claude_pid())}))
        return
    event = json.load(sys.stdin)
    record(
        log,
        "hook",
        event=event.get("hook_event_name"),
        session_id=event.get("session_id"),
        tool_use_id=event.get("tool_use_id"),
        how=event.get("source"),
    )


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
