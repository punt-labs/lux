"""Drive one Claude Code session in a private tmux server."""

from __future__ import annotations

import asyncio
import json
import shlex
import sys
import time
from collections.abc import Callable
from pathlib import Path

TOOL = "mcp__plugin_claude-wake_probe__probe"
ASK = f"Call the {TOOL} tool once, then reply done."
# The external-imports dialog defaults to "No", which is what we want.
DIALOGS = ("trust this folder", "local development", "external imports")


class Rig:
    """The scratch directory, its record and the private tmux server."""

    def __init__(self, work: Path, socket: str) -> None:
        self.work, self.socket = work, socket
        self.log = work / "log.jsonl"

    def tmux(self, *args: str) -> str:
        """Run one tmux command on the private server."""

        async def run() -> str:
            process = await asyncio.create_subprocess_exec(
                "tmux", "-L", self.socket, *args, stdout=asyncio.subprocess.PIPE
            )
            out, _ = await process.communicate()
            return out.decode()

        return asyncio.run(run())

    def entries(self) -> list[dict[str, object]]:
        """Return every record so far."""
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def count(self, key: str, value: str) -> int:
        """Count records whose ``key`` is ``value``."""
        return sum(entry.get(key) == value for entry in self.entries())

    def step(self, label: str) -> None:
        """Mark the record and tell the operator where the run is."""
        sys.stdout.write(f"=== {label}\n")
        sys.stdout.flush()
        with self.log.open("a") as out:
            out.write(json.dumps({"source": "step", "label": label}) + "\n")


class Pane:
    """One Claude Code session in a tmux window."""

    def __init__(
        self,
        rig: Rig,
        name: str,
        *extra: str,
        plugin: str = "claude-wake",
        allowed: str = TOOL,
        channel: bool = True,
    ) -> None:
        self.rig, self.name = rig, name
        claude = (
            "claude",
            "--model=haiku",
            "--permission-mode=manual",
            "--setting-sources=project,local",
            f"--plugin-dir={rig.work / 'plugin'}",
            f"--allowedTools={allowed}",
            *(
                [f"--dangerously-load-development-channels=plugin:{plugin}@inline"]
                if channel
                else []
            ),
            *extra,
        )
        size = ("-x", "200", "-y", "50", "-c", str(rig.work / "checkout"))
        rig.tmux("new-session", "-d", "-s", name, *size, shlex.join(claude))

    def screen(self) -> str:
        """Return what the session shows now."""
        return self.rig.tmux("capture-pane", "-p", "-t", self.name)

    def pid(self) -> str:
        """Return the Claude Code process id."""
        show = ("display-message", "-p", "-t", self.name, "#{pane_pid}")
        return self.rig.tmux(*show).strip()

    def submit(self, text: str) -> None:
        """Type ``text`` and press Enter."""
        self.rig.tmux("send-keys", "-t", self.name, "-l", text)
        time.sleep(1.5)
        self.rig.tmux("send-keys", "-t", self.name, "Enter")

    def start(self) -> None:
        """Answer the start-up dialogs, then wait for the tool list."""
        before = self.rig.count("method", "tools/list")

        self.answer_dialogs(
            lambda: self.rig.count("method", "tools/list") > before, "tool list"
        )

    def answer_dialogs(self, done: Callable[[], bool], what: str) -> None:
        """Press Enter on each start-up dialog until done."""

        def ready() -> bool:
            if any(dialog in self.screen() for dialog in DIALOGS):
                self.rig.tmux("send-keys", "-t", self.name, "Enter")
                time.sleep(2)
            return done()

        self.wait(ready, what)
        time.sleep(4)

    def ask(self) -> None:
        """Ask for one tool call and wait for it."""
        before = self.rig.count("method", "tools/call")
        self.submit(ASK)
        self.wait(lambda: self.rig.count("method", "tools/call") > before, "tool call")
        time.sleep(5)

    def click(self) -> None:
        """Click for this process and wait for the woken turn's tool call."""
        before = self.rig.count("method", "tools/call")
        (self.rig.work / "clicks" / self.pid()).touch()
        sys.stdout.write(f"{self.name}: click for claude pid {self.pid()}\n")

        def woken() -> bool:
            return self.rig.count("method", "tools/call") > before

        self.wait(woken, "woken tool call")
        time.sleep(5)
        sys.stdout.write(f"{self.name}: woke and called the tool\n")

    def wait(self, done: Callable[[], bool], what: str) -> None:
        """Poll for ``done``; fail with the screen after 90 seconds."""
        deadline = time.monotonic() + 90
        while not done():
            if time.monotonic() > deadline:
                raise SystemExit(f"{self.name}: no {what}\n{self.screen()}")
            time.sleep(1)
