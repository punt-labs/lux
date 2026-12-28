"""Show that the MCP library's idle reap does not end an idle Claude Code session.

Usage: ``idle_reap.py <empty work dir> <port>``. It serves luxd's app itself,
with the 30-minute reap cut to 10 seconds, starts one real session, leaves it
idle well past that and then wakes it.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

import anyio
import uvicorn
from lux_wake import sessions, start, write_plugin
from pane import Rig

from punt_lux.hub import mcp_transport
from punt_lux.hub.inbox import offer
from punt_lux.hub.luxd import build_app
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.tools.tools import OPERATIONS
from punt_lux.wire.model.ids import Topic
from punt_lux.wire.model.messages.observer import ObserverMessage

REAP_SECONDS = 10.0
IDLE_SECONDS = 45.0


def serve(port: int) -> uvicorn.Server:
    """Serve luxd's app on a background thread with the short reap."""
    mcp_transport.SESSION_IDLE_TIMEOUT_SECONDS = REAP_SECONDS
    config = uvicorn.Config(build_app(), port=port, log_level="warning")
    server = uvicorn.Server(config)
    threading.Thread(target=lambda: anyio.run(server.serve), daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    return server


def main(work: Path, port: int) -> None:
    """Idle one session past the reap, then deliver a menu click to it."""
    for name in [n for n in os.environ if n.startswith("CLAUDE")]:
        del os.environ[name]
    server = serve(port)
    rig = Rig(work.resolve(), f"lux-idle-{port}")
    write_plugin(rig, port)
    try:
        pane = start(rig, port, "a", 1)
        time.sleep(IDLE_SECONDS)
        rig.step(f"sessions after {IDLE_SECONDS:.0f}s idle: {sessions(port)}")
        (scene,) = OPERATIONS.list_scenes().scenes
        click = ObserverMessage(topic=Topic("lux.menu"), payload={"item": "go"})
        rig.step(
            f"delivered: {offer(ConnectionId(scene.owners[0].connection_id), click)}"
        )
        pane.wait(lambda: "WOKE event:lux.menu" in pane.screen(), "woken reply")
        rig.step("woke after idling past the reap")
    finally:
        rig.tmux("kill-server")
        server.should_exit = True


if __name__ == "__main__":
    main(Path(sys.argv[1]), int(sys.argv[2]))
