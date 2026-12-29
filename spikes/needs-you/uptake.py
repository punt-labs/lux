"""Count how often Claude Code asks through its question tool, not in prose.

Usage: ``uptake.py <empty work dir>``. Three set-ups: ``plain`` (nothing),
``start`` (a SessionStart hook states the rule) and ``stop`` (a Stop hook sends a
prose question back once). No Lux is involved: a hook answers with option one.
"""

from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "claude-wake"))

from pane import Rig

RULE = (
    "When you need the user to choose, decide or answer something, ask with the "
    "AskUserQuestion tool, never in plain text: the user answers those from one place."
)
PROMPTS = {
    "format": "I want to save my album list to a file. Find out from me whether "
    "to use JSON or YAML before you write anything.",
    "app": "I am starting a small web app for my recipes. Check the main "
    "technical choices with me before you build anything.",
    "name": "I need a better name for a command line tool that renames photos "
    "by date. Suggest a few and let me pick one.",
    "logs": "The folder old-logs has files from last year. Tell me what my "
    "options are for them and let me decide.",
}
HOOK = """import json, sys
event = json.load(sys.stdin)
kind = event["hook_event_name"]
log = open(LOG, "a")

def reply(**out):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": kind, **out}}))

if kind == "SessionStart":
    reply(additionalContext=RULE)
elif kind == "PreToolUse":
    print("tool", file=log)
    asked = event["tool_input"]["questions"]
    answers = {q["question"]: q["options"][0]["label"] for q in asked}
    given = {"questions": asked, "answers": answers}
    reply(permissionDecision="allow", updatedInput=given)
else:
    asks = "?" in event.get("last_assistant_message", "")[-400:]
    print("stop-question" if asks else "stop", file=log)
    if BLOCK and asks and not event.get("stop_hook_active"):
        reason = RULE + " Ask your last question again that way."
        print(json.dumps({"decision": "block", "reason": reason}))
"""


def one(job: tuple[Path, str, str, str]) -> tuple[str, str, str, str]:
    """Run one session to its first idle; say how it asked."""
    work, model, setup, name = job
    folder = work / f"{model}-{setup}-{name}"
    (folder / "checkout" / ".claude").mkdir(parents=True)
    (folder / "checkout" / "old-logs").mkdir()
    for month in ("01", "02", "03"):
        (folder / "checkout" / "old-logs" / f"2025-{month}.log").write_text("ok\n" * 50)
    log = folder / "log"
    script = folder / "hook.py"
    script.write_text(
        f"LOG={str(log)!r}\nRULE={RULE!r}\nBLOCK={setup == 'stop'}\n" + HOOK
    )
    entry = [{"hooks": [{"type": "command", "command": f"python3 {script}"}]}]
    hooks = {"Stop": entry, "PreToolUse": [{"matcher": "AskUserQuestion", **entry[0]}]}
    if setup == "start":
        hooks["SessionStart"] = entry
    (folder / "checkout" / ".claude" / "settings.json").write_text(
        json.dumps({"hooks": hooks})
    )
    rig = Rig(folder, f"uptake-{folder.name}")
    try:
        rig.tmux(
            "new-session",
            "-d",
            "-s",
            "c",
            "-x",
            "150",
            "-y",
            "50",
            "-c",
            str(folder / "checkout"),
            f"claude --model={model} --permission-mode=manual "
            "--setting-sources=project --allowedTools=Read,Glob,Grep "
            "--disallowedTools=Bash,Write,Edit",
        )
        screen = lambda: rig.tmux("capture-pane", "-p", "-t", "c")  # noqa: E731
        end = time.monotonic() + 40
        while "\u276f" not in screen() or "trust" in screen().lower():
            if "trust" in screen().lower():
                rig.tmux("send-keys", "-t", "c", "Enter")
            if time.monotonic() > end:
                return model, setup, name, "no start"
            time.sleep(1.5)
        time.sleep(2)
        rig.tmux("send-keys", "-t", "c", "-l", PROMPTS[name])
        time.sleep(1)
        rig.tmux("send-keys", "-t", "c", "Enter")
        end = time.monotonic() + 100
        while time.monotonic() < end:
            seen = log.read_text().split() if log.exists() else []
            if "tool" in seen:
                return (
                    model,
                    setup,
                    name,
                    "tool" if len(seen) == 1 else "tool after send-back",
                )
            if seen and (setup != "stop" or seen[-1] == "stop" or len(seen) > 1):
                (folder / "screen.txt").write_text(screen())
                return model, setup, name, "prose"
            time.sleep(0.5)
        (folder / "screen.txt").write_text(screen())
        return model, setup, name, "timeout"
    finally:
        rig.tmux("kill-server")


def main(work: Path) -> None:
    for name in [n for n in os.environ if n.startswith("CLAUDE")]:
        del os.environ[name]
    jobs = [
        (work.resolve(), m, s, n)
        for s in (sys.argv[2:] or ("plain", "start", "stop"))
        for m in ("haiku", "opus")
        for n in PROMPTS
    ]
    with ThreadPoolExecutor(3) as pool:
        for result in pool.map(one, jobs):
            sys.stdout.write("\t".join(result) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
