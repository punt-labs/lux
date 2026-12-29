"""Answer Claude Code's own question and permission prompts from a Lux window.

Claude Code runs this as a hook. ``NEEDS_YOU_HOME`` names the demo stack's home,
``NEEDS_YOU_RUN`` its socket folder and ``NEEDS_YOU_LOG`` a file for the record.
Printing nothing hands the prompt back to the terminal.
"""

from __future__ import annotations

import asyncio
import json
import os
import signal
import sys
import time
from pathlib import Path

os.environ["HOME"] = os.environ["NEEDS_YOU_HOME"]
os.environ["LUX_SOCKET"] = os.environ["NEEDS_YOU_RUN"] + "/display.sock"
os.environ["XDG_RUNTIME_DIR"] = os.environ["NEEDS_YOU_RUN"]

from punt_lux.client import LuxClient
from punt_lux.client.end_server import EndServer
from punt_lux.client.rest_transport import HubUnavailableError
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.operations import OpError, RenderRequest

SCENE = "needs-you"
TOPIC = "needs-you.answer"


def note(what: str, **more: object) -> None:
    """Append one timed line to the record."""
    with Path(os.environ["NEEDS_YOU_LOG"]).open("a") as out:
        out.write(json.dumps({"at": time.time(), "what": what, **more}) + "\n")


def button(name: str, label: str, value: str) -> dict[str, object]:
    """Return a button that publishes ``value``."""
    publish = {"topic": TOPIC, "payload": {"value": value}}
    return {"kind": "button", "id": name, "label": label, "publish": publish}


async def ask(text: str, options: list[tuple[str, str]]) -> str:
    """Show the choices; return the one clicked, or "" when it is closed."""
    answer: asyncio.Future[str] = asyncio.get_running_loop().create_future()

    def settle(value: str) -> None:
        if not answer.done():
            answer.set_result(value)

    async def ended(_frame: str, _generation: object) -> None:
        settle("")

    ends = EndServer(ended)
    ready = asyncio.Event()
    who = ClientIdentity(kind="app", name=f"needs-you-{os.getpid()}", lease_ttl=30)
    client = LuxClient.for_identity(who, ends=ends)
    listener = client.listener(
        on_callback=lambda _n: None,
        on_event=lambda _t, payload: settle(str(payload["value"])),
        on_connect=ready.set,
        ends=ends,
    )
    listener.subscribe(TOPIC)
    leg = asyncio.create_task(listener.listen())
    loop = asyncio.get_running_loop()
    # Claude Code stops a hook it no longer needs; take the window away then.
    loop.add_signal_handler(signal.SIGTERM, lambda: (note("stopped"), settle("")))
    try:
        await asyncio.wait_for(ready.wait(), 2)
        rows = [
            button(f"o{n}", f"{n}  {label}  {about}".rstrip(), label)
            for n, (label, about) in enumerate(options, 1)
        ]
        shown = await client.scene.show(
            RenderRequest.model_validate(
                {
                    "scene_id": SCENE,
                    "title": "Needs you",
                    "elements": [{"kind": "text", "id": "q", "content": text}, *rows],
                    "frame": {
                        "flags": {"floating": True},
                        "lifetime": "owned",
                        "end_action": "owner",
                    },
                }
            )
        )
        if isinstance(shown, OpError):
            note("refused", reason=shown.reason)
            return ""
        note("shown")
        return await answer
    finally:
        leg.cancel()
        await client.scene.clear(SCENE)
        note("cleared")


async def answer_question(call: dict) -> dict | None:
    """Ask each question in turn; None hands them all back."""
    answers = {}
    for item in call["questions"]:
        options = [(o["label"], o.get("description", "")) for o in item["options"]]
        picked = await ask(item["question"], options)
        if not picked:
            return None
        answers[item["question"]] = picked
    return {"questions": call["questions"], "answers": answers}


async def main() -> None:
    """Read the call, ask in Lux, print the decision."""
    event = json.load(sys.stdin)
    kind, tool, call = (
        event[k] for k in ("hook_event_name", "tool_name", "tool_input")
    )
    note("hook", kind=kind, tool=tool)
    if tool == "AskUserQuestion":
        updated = await answer_question(call)
        if updated is None:
            note("handed back")
            return
        note("answered", answers=updated["answers"])
        if kind == "PreToolUse":
            out = {"permissionDecision": "allow", "updatedInput": updated}
        else:
            out = {"decision": {"behavior": "allow", "updatedInput": updated}}
    else:
        what = call.get("command") or json.dumps(call)[:300]
        picked = await ask(f"Allow {tool}? {what}", [("Allow once", ""), ("Deny", "")])
        note("permission", picked=picked)
        if not picked:
            return
        decision = {"behavior": "allow"}
        if picked == "Deny":
            decision = {"behavior": "deny", "message": "The user said no in Lux."}
        out = {"decision": decision}
    reply = {"hookSpecificOutput": {"hookEventName": kind, **out}}
    sys.stdout.write(json.dumps(reply))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (HubUnavailableError, TimeoutError) as exc:
        note("no lux", reason=str(exc))
