"""What a real Claude Code session gets when the Hub, proxy or flag is missing.

Usage: ``recovery.py <empty work dir> <port> <down|restart|noflag|noproxy>``,
run from the repository root. The Hub is luxd's app in a child process with a
private HOME, so it can be killed and started again on the same port, and it
touches no other Lux. A spike-only route stands in for a menu click.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from http.client import HTTPConnection
from pathlib import Path

import uvicorn
from lux_wake import TOOLS, write_plugin
from pane import Pane, Rig

from punt_lux.hub import mcp_transport
from punt_lux.hub.inbox import offer
from punt_lux.hub.luxd import build_app
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.tools.tools import OPERATIONS
from punt_lux.wire.model.ids import Topic
from punt_lux.wire.model.messages.observer import ObserverMessage

SUBSCRIBE = (
    'Call topic_subscribe(topic="{topic}") with the lux tools, then reply READY. '
    "Later, if a lux notice says input is waiting, call topic_recv and reply with "
    "the word WOKE followed by the exact line it returned. If the lux tools are "
    "unavailable, reply UNAVAILABLE."
)


def serve(port: int, reap: float = 0.0) -> None:
    """Serve luxd's app with a route that clicks every tool session."""
    if reap:
        mcp_transport.SESSION_IDLE_TIMEOUT_SECONDS = reap
    app = build_app()

    def click() -> int:
        message = ObserverMessage(topic=Topic("lux.menu"), payload={"item": "go"})
        clients = OPERATIONS.list_clients().clients
        return sum(offer(ConnectionId(c.connection_id), message) for c in clients)

    app.add_api_route("/spike-click", click, methods=["GET"])
    uvicorn.run(app, port=port, log_level="info")


class Hub:
    """The child Hub process, started and killed on one port."""

    def __init__(self, work: Path, port: int, reap: float = 0.0) -> None:
        self.work, self.port, self.reap = work, port, reap
        self.child: subprocess.Popen[bytes] | None = None

    def start(self) -> None:
        """Start the Hub and wait until it answers."""
        for name in ("hubhome", "run"):
            (self.work / name).mkdir(exist_ok=True)
        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(self.work / "hubhome"),
            "XDG_RUNTIME_DIR": str(self.work / "run"),
            "LUX_TELEMETRY": "off",
            "PUNT_TELEMETRY": "off",
        }
        command = [sys.executable, __file__, "serve", str(self.port), str(self.reap)]
        with (self.work / "hub.log").open("ab") as log:
            self.child = subprocess.Popen(  # noqa: S603 - this file, own args
                command, env=env, stdout=log, stderr=log
            )
        deadline = time.monotonic() + 30
        while True:
            try:
                self.get("/health")
                return
            except OSError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.2)

    def stop(self) -> None:
        """Kill the Hub this object started."""
        if self.child is not None:
            self.child.kill()
            self.child.wait()
            self.child = None

    def get(self, path: str) -> str:
        """Return the body of one GET."""
        connection = HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            connection.request("GET", path)
            return connection.getresponse().read().decode()
        finally:
            connection.close()

    def log_lines(self, word: str) -> int:
        """Count the Hub log lines holding ``word``."""
        return (self.work / "hub.log").read_text().count(word)


def show(rig: Rig, pane: Pane, label: str) -> None:
    """Record what the session shows now."""
    rig.step(f"{label}\n{pane.screen().rstrip()}")


def subscribe(pane: Pane, topic: str) -> None:
    """Ask the session to subscribe and wait for its answer."""
    before = pane.screen().count("● ")
    pane.submit(SUBSCRIBE.format(topic=topic))

    def answered() -> bool:
        screen = pane.screen()
        return screen.count("● ") > before and (
            "● READY" in screen or "UNAVAILABLE" in screen
        )

    pane.wait(answered, "answer to the subscribe request")
    time.sleep(3)


def click(rig: Rig, hub: Hub, pane: Pane) -> None:
    """Click, and report whether the session woke within 30 seconds."""
    before = pane.screen().count("● WOKE")
    rig.step(f"clicked; inboxes reached: {hub.get('/spike-click')}")
    deadline = time.monotonic() + 30
    while pane.screen().count("● WOKE") == before and time.monotonic() < deadline:
        time.sleep(1)
    rig.step(f"woke: {pane.screen().count('● WOKE') > before}")


def open_session(rig: Rig, mode: str) -> Pane:
    """Start one session and wait for its prompt."""
    pane = Pane(rig, "a", plugin="lux-dev", allowed=TOOLS, channel=mode != "noflag")
    pane.answer_dialogs(lambda: "? for shortcuts" in pane.screen(), "prompt")
    return pane


def mcp_panel(rig: Rig, pane: Pane) -> None:
    """Record the /mcp panel."""
    pane.submit("/mcp")
    time.sleep(5)
    show(rig, pane, "/mcp")
    rig.tmux("send-keys", "-t", pane.name, "Escape")
    time.sleep(2)


def run(rig: Rig, hub: Hub, mode: str) -> None:
    """Drive the chosen case."""
    if mode != "down":
        hub.start()
    pane = open_session(rig, mode)
    if mode == "down":
        time.sleep(45)
        show(rig, pane, "45s with no Hub")
        hub.start()
        time.sleep(15)
        mcp_panel(rig, pane)
        for server in ("lux", "lux-notices"):
            pane.submit(f"/mcp reconnect plugin:lux-dev:{server}")
            time.sleep(10)
        show(rig, pane, "after reconnecting both")
        subscribe(pane, "t")
        click(rig, hub, pane)
        show(rig, pane, "after the click")
        return
    show(rig, pane, "at the first prompt")
    if mode == "noproxy":
        mcp_panel(rig, pane)
        return
    subscribe(pane, "t")
    click(rig, hub, pane)
    show(rig, pane, "after the first click")
    if mode == "noflag":
        mcp_panel(rig, pane)
        return
    hub.stop()
    rig.step("Hub killed")
    time.sleep(12)
    hub.start()
    rig.step("Hub started again")
    time.sleep(10)
    rig.step(f"wake sockets accepted so far: {hub.log_lines('/wake?process=')}")
    subscribe(pane, "t")
    click(rig, hub, pane)
    show(rig, pane, "after the restart")


def main(work: Path, port: int, mode: str) -> None:
    """Run one case and stop everything it started."""
    for name in [n for n in os.environ if n.startswith("CLAUDE")]:
        del os.environ[name]
    rig = Rig(work.resolve(), f"lux-recovery-{port}")
    write_plugin(rig, port, "/usr/bin:/bin" if mode == "noproxy" else "")
    hub = Hub(rig.work, port)
    try:
        run(rig, hub, mode)
    finally:
        rig.tmux("kill-server")
        hub.stop()


if __name__ == "__main__":
    if sys.argv[1] == "serve":
        serve(int(sys.argv[2]), float(sys.argv[3]))
    else:
        main(Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3])
