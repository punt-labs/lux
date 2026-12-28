"""Show that the MCP library's idle reap does not end an idle Claude Code session.

Usage: ``idle_reap.py <empty work dir> <port>``. The Hub is the child process of
``recovery.py``, with the 30-minute reap cut to 10 seconds. One real session is
left idle well past that and then clicked.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from lux_wake import start, write_plugin
from pane import Rig
from recovery import Hub

REAP_SECONDS = 10.0
IDLE_SECONDS = 45.0


def main(work: Path, port: int) -> None:
    """Idle one session past the reap, then click it."""
    for name in [n for n in os.environ if n.startswith("CLAUDE")]:
        del os.environ[name]
    rig = Rig(work.resolve(), f"lux-idle-{port}")
    write_plugin(rig, port)
    hub = Hub(rig.work, port, REAP_SECONDS)
    try:
        hub.start()
        pane = start(rig, port, "a", 1)
        time.sleep(IDLE_SECONDS)
        rig.step(f"after {IDLE_SECONDS:.0f}s idle: {hub.get('/health')}")
        rig.step(f"clicked; inboxes reached: {hub.get('/spike-click')}")
        pane.wait(lambda: "WOKE event:lux.menu" in pane.screen(), "woken reply")
        rig.step("woke after idling past the reap")
    finally:
        rig.tmux("kill-server")
        hub.stop()


if __name__ == "__main__":
    main(Path(sys.argv[1]), int(sys.argv[2]))
