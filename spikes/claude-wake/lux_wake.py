"""Prove that a button click in a Lux window wakes the session that showed it.

Usage: ``lux_wake.py <empty work dir>``, run from the repository root after
``python -m tools.demo_stack --state .tmp/wake.json start``. Two real Claude
Code sessions load a copy of the shipped plugin that names the demo stack's
port, so nothing reaches any other Lux. Then one button is clicked.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import sys
import time
from http.client import HTTPConnection
from pathlib import Path

from pane import Pane, Rig

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.demo_stack.driver import StackDriver  # noqa: E402
from tools.demo_stack.state import StackState  # noqa: E402

# Session a shows first, so its frame tiles on the left; its button is here.
SHIP_A = (44, 84)
PREFIX = "mcp__plugin_lux-dev_lux__"
TOOLS = ",".join(
    f"{PREFIX}{n}" for n in ("topic_subscribe", "scene_show", "topic_recv")
)
ASK = (
    "Do exactly this with the lux tools, then reply READY and stop. First "
    'topic_subscribe(topic="wake.{who}"). Then scene_show(scene_id="deploy-{who}", '
    'title="Deploy {who}", elements=[{{"kind":"text","id":"q","content":"Ship '
    'build 4127 to production?"}},{{"kind":"button","id":"go-{who}","label":'
    '"Ship it","publish":{{"topic":"wake.{who}","payload":{{"by":"{who}"}}}}}}]). '
    "Later, if a lux notice says input is waiting, call topic_recv and reply with "
    "the word WOKE followed by the exact line it returned."
)
ASK_ONE = ASK + (
    " For this test, on each notice call topic_recv exactly once, never a second"
    " time, even though the notice asks for more; then end your turn."
)


def write_plugin(rig: Rig, port: int, path: str = "") -> None:
    """Copy the shipped manifest and wake scripts, pointed at the demo Hub."""
    plugin = rig.work / "plugin"
    for name in (".claude-plugin/plugin.json", "hooks"):
        (plugin / name).parent.mkdir(parents=True, exist_ok=True)
    for name in ("claude-process.sh", "lux-headers.sh", "lux-notices.sh"):
        (plugin / "hooks").mkdir(exist_ok=True)
        shutil.copy(ROOT / "plugin" / "hooks" / name, plugin / "hooks" / name)
    shipped = (ROOT / "plugin" / ".claude-plugin" / "plugin.json").read_text()
    manifest = json.loads(shipped.replace(":8430/", f":{port}/"))
    # The proxy writes its log under HOME; keep it out of the operator's.
    home = str(rig.work / "home")
    manifest["mcpServers"]["lux-notices"]["env"] = {
        "HOME": home,
        "PUNT_TELEMETRY": "off",
    } | ({"PATH": path} if path else {})
    (plugin / ".claude-plugin" / "plugin.json").write_text(json.dumps(manifest))
    marker = rig.work / "checkout" / ".punt-labs" / "lux" / "enabled"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.touch()


def sessions(port: int) -> int:
    """Return how many tool sessions a Hub holds."""
    hub = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        hub.request("GET", "/health")
        return int(json.loads(hub.getresponse().read())["sessions"])
    finally:
        hub.close()


def scene(state: StackState, who: str) -> None:
    """Check the window belongs to the session's process id."""
    listed = json.loads(StackDriver(state).scenes())["scenes"]
    (found,) = [s for s in listed if s["local_id"] == f"deploy-{who}"]
    owner = found["owners"][0]["connection_id"]
    if not owner.startswith("claude-lux-dev."):
        msg = f"session {who} has no process id: {owner}"
        raise SystemExit(msg)


def start(rig: Rig, port: int, who: str, count: int, ask: str = ASK) -> Pane:
    """Start one session and have it subscribe and show its own window."""
    pane = Pane(rig, who, plugin="lux-dev", allowed=TOOLS)
    pane.answer_dialogs(lambda: sessions(port) >= count, "tool session")
    pane.submit(ask.format(who=who))
    pane.wait(lambda: "● READY" in pane.screen(), "READY")
    return pane


def partial_read(rig: Rig, state: StackState) -> None:
    """Click twice, let the session read one, and click again."""
    driver = StackDriver(state)
    pane = start(rig, state.hub_port, "a", 1, ASK_ONE)
    time.sleep(5)
    # Claude is paused so both clicks are waiting before it can read either.
    # tmux resumes a stopped pane at once, so tmux is stopped first.
    group = os.getpgid(int(pane.pid()))
    server = int(rig.tmux("display-message", "-p", "#{pid}"))
    os.kill(server, signal.SIGSTOP)
    os.killpg(group, signal.SIGSTOP)
    try:
        for _ in range(2):
            rig.step(driver.click(*SHIP_A, expect_event=True, expect_element="go-a"))
            time.sleep(1)
    finally:
        os.killpg(group, signal.SIGCONT)
        os.kill(server, signal.SIGCONT)
    pane.wait(lambda: "WOKE event:wake.a" in pane.screen(), "first woken reply")
    time.sleep(10)
    if pane.screen().count("WOKE event") != 1:
        msg = "the session did not stop after one read"
        raise SystemExit(msg + "\n" + pane.screen())
    rig.step("after two clicks and one read\n" + pane.screen().rstrip())
    clicked = time.monotonic()
    rig.step(driver.click(*SHIP_A, expect_event=True, expect_element="go-a"))
    pane.wait(lambda: pane.screen().count("WOKE event") >= 2, "second woken reply")
    rig.step(f"the third click woke it, {time.monotonic() - clicked:.0f}s after")
    rig.step("after the third click\n" + pane.screen().rstrip())


def main(work: Path, mode: str = "") -> None:
    """Click session a's button: a wakes, b stays idle.

    With --partial-read, one session reads one of two clicks before a third.
    With --no-proxy the notice server cannot find mcp-proxy, and one session
    must still be able to use the Lux tools.
    """
    for name in [n for n in os.environ if n.startswith("CLAUDE")]:
        del os.environ[name]
    state = StackState.load(ROOT / ".tmp" / "wake.json")
    driver = StackDriver(state)
    rig = Rig(work.resolve(), f"lux-wake-{state.hub_port}")
    write_plugin(rig, state.hub_port, "/usr/bin:/bin" if mode == "--no-proxy" else "")
    try:
        if mode == "--partial-read":
            partial_read(rig, state)
            return
        if mode:
            start(rig, state.hub_port, "a", 1)
            scene(state, "a")
            rig.step("without mcp-proxy the session subscribed and showed its window")
            return
        a = start(rig, state.hub_port, "a", 1)
        b = start(rig, state.hub_port, "b", 2)
        time.sleep(5)
        rig.step("both idle; clicking the button in session a's window")
        clicked = time.monotonic()
        scene(state, "a")
        rig.step(driver.click(*SHIP_A, expect_event=True, expect_element="go-a"))
        a.wait(lambda: "WOKE event:wake.a" in a.screen(), "woken reply")
        rig.step(f"a woke, {time.monotonic() - clicked:.0f}s after the click")
        time.sleep(10)
        rig.step(f"b stayed idle: {'WOKE event' not in b.screen()}")
        rig.step("session a\n" + a.screen().rstrip())
        rig.step("session b\n" + b.screen().rstrip())
    finally:
        rig.tmux("kill-server")


if __name__ == "__main__":
    main(Path(sys.argv[1]), *sys.argv[2:])
