"""A scratch stdio channel server: declares its Claude pid, wakes on a "click".

A click is a file ``<clicks>/<pid>``. Only the server launched by that Claude
Code process takes it, which is the pairing under test. The pid comes from the
launching shell's ``$PPID``, as the plugin's proxy script would pass it.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

from record import record

LOG, CLICKS, CLAUDE = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])


def send(message: dict[str, object]) -> None:
    """Write one JSON-RPC message to Claude Code."""
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
    sys.stdout.flush()


def watch() -> None:
    """Turn a click file for this Claude process into one channel notice."""
    mine = CLICKS / str(CLAUDE)
    while True:
        if mine.exists():
            mine.unlink()
            record(LOG, "click-taken", claude=CLAUDE)
            params = {"content": "Lux: a click is waiting. Call the probe tool."}
            send({"method": "notifications/claude/channel", "params": params})
        time.sleep(0.2)


def main() -> None:
    """Serve the MCP handshake, then watch for clicks."""
    record(LOG, "stdio-start", claude=CLAUDE)
    for line in sys.stdin:
        body = json.loads(line)
        method = body.get("method", "")
        if method == "initialize":
            result: dict[str, object] = {
                "protocolVersion": body["params"]["protocolVersion"],
                "capabilities": {"experimental": {"claude/channel": {}}},
                "serverInfo": {"name": "notices", "version": "0"},
            }
            send({"id": body["id"], "result": result})
        elif method == "notifications/initialized":
            threading.Thread(target=watch, daemon=True).start()
        elif "id" in body:
            send({"id": body["id"], "result": {"tools": []}})


if __name__ == "__main__":
    main()
