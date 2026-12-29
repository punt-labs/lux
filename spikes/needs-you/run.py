"""Drive real Claude Code sessions whose prompts are answered from a Lux window.

Usage: ``run.py <empty work dir> <case>...`` from the repository root, after
``python -m tools.demo_stack --state .tmp/ask.json start``. Nothing tells the
session about Lux: only the hook does.
"""

from __future__ import annotations

import json
import os
import shlex
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "spikes" / "claude-wake")]

from pane import Rig  # noqa: E402

from tools.demo_stack.driver import StackDriver  # noqa: E402
from tools.demo_stack.errors import StackError  # noqa: E402
from tools.demo_stack.state import StackState  # noqa: E402

HOOK = Path(__file__).with_name("ask_hook.py")
MODEL = os.environ.get("SPIKE_MODEL", "haiku")
ASK = (
    "I want to save my album list to a file. Before you write anything, find out "
    "from me with the AskUserQuestion tool whether to use JSON or YAML. Then just "
    "reply CHOSEN and the format."
)
RUN = "Run this shell command: touch made-by-claude.txt . Then reply FINISHED."


def say(*words: object) -> None:
    """Print one line at once."""
    sys.stdout.write("\t".join(map(str, words)) + "\n")
    sys.stdout.flush()


class Case:
    """One session, its hook settings and its record."""

    def __init__(
        self,
        work: Path,
        name: str,
        event: str,
        timeout: int,
        home: str,
        *,
        watch: bool = False,
    ) -> None:
        self.name, self.dir = name, work / name
        self.state = StackState.load(ROOT / ".tmp" / "ask.json")
        self.driver = StackDriver(self.state)
        checkout = self.dir / "checkout"
        (checkout / ".claude").mkdir(parents=True)
        self.log = self.dir / "hook.jsonl"
        env = {
            "NEEDS_YOU_HOME": home or str(self.state.home),
            "NEEDS_YOU_RUN": str(self.state.run_dir),
            "NEEDS_YOU_LOG": str(self.log),
        }
        run = shlex.join(
            ["env", *(f"{k}={v}" for k, v in env.items()), sys.executable, str(HOOK)]
        )
        hook = {"type": "command", "command": run, "timeout": timeout}
        settings = {
            "hooks": {
                event: [
                    {
                        "matcher": "AskUserQuestion|Bash"
                        if event == "PermissionRequest"
                        else "AskUserQuestion",
                        "hooks": [hook],
                    }
                ]
            }
        }
        if watch:
            for signal in ("PostToolUse", "PostToolUseFailure", "Stop"):
                say = {
                    "type": "command",
                    "command": f"echo {signal} >> {self.dir}/signals",
                }
                settings["hooks"][signal] = [{"hooks": [say]}]
            (self.dir / "signals").touch()
        (checkout / ".claude" / "settings.json").write_text(json.dumps(settings))
        self.rig = Rig(self.dir, f"needs-you-{name}")
        claude = (
            f"claude --model={MODEL} --permission-mode=manual --setting-sources=project"
        )
        self.rig.tmux(
            "new-session",
            "-d",
            "-s",
            "c",
            "-x",
            "150",
            "-y",
            "45",
            "-c",
            str(checkout),
            claude,
        )

    def screen(self) -> str:
        return self.rig.tmux("capture-pane", "-p", "-t", "c")

    def keys(self, *names: str) -> None:
        self.rig.tmux("send-keys", "-t", "c", *names)

    def record(self) -> list[dict]:
        return (
            [json.loads(x) for x in self.log.read_text().splitlines()]
            if self.log.exists()
            else []
        )

    def saw(self, what: str) -> bool:
        return any(e["what"] == what for e in self.record())

    def wait(self, done, what: str, limit: float = 60) -> float:
        start = time.monotonic()
        while not done():
            if time.monotonic() - start > limit:
                raise SystemExit(
                    f"{self.name}: no {what}\n{self.screen()}\n{self.record()}"
                )
            time.sleep(0.25)
        return time.monotonic() - start

    def begin(self, text: str) -> None:
        def ready() -> bool:
            if "trust" in self.screen().lower():
                self.keys("Enter")
                time.sleep(1.5)
            return "\u276f" in self.screen() and "trust" not in self.screen().lower()

        self.wait(ready, "prompt")
        time.sleep(2)
        self.keys("-l", text)
        time.sleep(1)
        self.keys("Enter")

    def show(self, label: str) -> None:
        body = "\n".join(x for x in self.screen().splitlines() if x.strip())
        say(f"--- {self.name}: {label}\n{body}\n")

    def shoot(self, label: str) -> None:
        self.driver.screenshot(self.dir / f"{label}.png")

    def click(self, element: str) -> None:
        time.sleep(1)
        # Only the owner may inspect a scene, so click where the button is painted.
        row = {"o1": 128, "o2": 152}[element]
        self.driver.click(60, row, expect_event=True, expect_element=element)


def pre(work: Path) -> None:
    """PreToolUse: what the terminal shows while it waits, then a Lux answer."""
    c = Case(work, "pre", "PreToolUse", 600, "")
    c.begin(ASK)
    c.wait(lambda: c.saw("shown"), "window")
    time.sleep(3)
    c.show("while Lux waits")
    c.shoot("asked")
    c.click("o2")
    took = c.wait(lambda: "● CHOSEN" in c.screen(), "reply")
    c.show(f"answered in Lux, reply {took:.1f}s after the click")


def both(work: Path) -> None:
    """PermissionRequest for a question: is the terminal prompt usable too?"""
    c = Case(work, "both", "PermissionRequest", 600, "")
    c.begin(ASK)
    c.wait(lambda: c.saw("shown"), "window")
    time.sleep(3)
    c.show("while Lux waits")
    c.click("o2")
    c.wait(lambda: "● CHOSEN" in c.screen(), "reply")
    c.show("answered in Lux")


def bothterm(work: Path) -> None:
    """The same, answered in the terminal: does the Lux window go away?"""
    c = Case(work, "bothterm", "PermissionRequest", 600, "")
    c.begin(ASK)
    c.wait(lambda: c.saw("shown"), "window")
    time.sleep(3)
    c.keys("Enter")
    c.wait(lambda: "● CHOSEN" in c.screen(), "reply")
    time.sleep(3)
    c.show(f"answered in the terminal; record {[e['what'] for e in c.record()]}")
    say("scenes left:", c.driver.scenes())


def stale(work: Path, name: str, text: str, key: str) -> None:
    """Answer in the terminal; list what Claude Code signals, then click late."""
    c = Case(work, name, "PermissionRequest", 600, "", watch=True)
    c.begin(text)
    c.wait(lambda: c.saw("shown"), "window")
    time.sleep(2)
    c.keys(key)
    time.sleep(8)
    say(
        name,
        "signals:",
        (c.dir / "signals").read_text().split(),
        "record:",
        [e["what"] for e in c.record()],
    )
    before = c.screen()
    c.click("o2")
    time.sleep(4)
    say(
        name,
        "late click record:",
        [e["what"] for e in c.record()],
        "terminal unchanged:",
        before == c.screen(),
    )
    c.show("after the late click")


def stale_ask(work: Path) -> None:
    stale(work, "stale_ask", ASK, "Enter")


def stale_yes(work: Path) -> None:
    stale(work, "stale_yes", RUN, "Enter")


def stale_no(work: Path) -> None:
    stale(work, "stale_no", RUN, "Escape")


def closed(work: Path) -> None:
    """Closing the window hands the question back to the terminal."""
    c = Case(work, "closed", "PreToolUse", 600, "")
    c.begin(ASK)
    c.wait(lambda: c.saw("shown"), "window")
    time.sleep(1)
    c.driver.key("ctrl+shift+w")
    c.wait(lambda: c.saw("handed back"), "hand back")
    time.sleep(2)
    c.show("window closed")


def nolux(work: Path) -> None:
    """With no Lux running the terminal prompt appears as usual."""
    empty = work / "empty-home"
    empty.mkdir()
    c = Case(work, "nolux", "PreToolUse", 600, str(empty))
    c.begin(ASK)
    c.wait(lambda: c.saw("no lux"), "fallback")
    e = c.record()
    time.sleep(2)
    c.show(f"no Lux: {e[-1]['at'] - e[0]['at']:.2f}s lost")


def late(work: Path) -> None:
    """A hook past its time limit hands the question back."""
    c = Case(work, "late", "PreToolUse", 12, "")
    c.begin(ASK)
    c.wait(lambda: c.saw("shown"), "window")
    time.sleep(16)
    c.show(f"after the limit; record {[e['what'] for e in c.record()]}")
    say("scenes left:", c.driver.scenes())


def allow(work: Path) -> None:
    """A permission prompt answered from Lux."""
    c = Case(work, "allow", "PermissionRequest", 600, "")
    c.begin(RUN)
    c.wait(lambda: c.saw("shown"), "window")
    time.sleep(3)
    c.show("while Lux waits")
    c.shoot("allow")
    c.click("o1")
    c.wait(lambda: (c.dir / "checkout" / "made-by-claude.txt").exists(), "file")
    time.sleep(4)
    c.show("allowed in Lux; the file exists")


def deny(work: Path) -> None:
    """A permission prompt refused from Lux."""
    c = Case(work, "deny", "PermissionRequest", 600, "")
    c.begin(RUN)
    c.wait(lambda: c.saw("shown"), "window")
    c.click("o2")
    time.sleep(10)
    made = (c.dir / "checkout" / "made-by-claude.txt").exists()
    c.show(f"denied in Lux; file exists: {made}")


def main(work: Path, *names: str) -> None:
    for name in [n for n in os.environ if n.startswith("CLAUDE")]:
        del os.environ[name]
    for name in names:
        try:
            globals()[name](work.resolve())
        except (SystemExit, StackError) as exc:
            say(f"!!! {exc}")
        finally:
            Rig(work, f"needs-you-{name}").tmux("kill-server")


if __name__ == "__main__":
    main(Path(sys.argv[1]), *sys.argv[2:])
