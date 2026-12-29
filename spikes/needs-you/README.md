# Needs you: answer Claude Code's prompts from Lux

A throwaway test for PL-600, run on 2026-12-28 with Claude Code 2.1.358.
Nothing here ships.

Question: can a Lux window answer Claude Code's own questions and permission
requests, without the agent being told about Lux?

Yes. A `PermissionRequest` hook does both, and the terminal prompt stays usable
while the Lux window is open. The first answer wins.

## Behaviour

| Case | Result |
|---|---|
| Question answered in Lux | Claude got the answer; reply 0.8 s after the click |
| Permission allowed in Lux | The command ran |
| Permission denied in Lux | The command did not run; Claude was told why |
| Question answered in the terminal first | Claude went on; `PostToolUse` fires; the Lux window stays until cleared |
| Permission allowed in the terminal first | The same |
| Permission refused in the terminal with Esc | The hook is stopped; its window closed itself |
| Lux clicked after a terminal answer | No effect |
| Session killed | The hook is stopped; its window closed itself |
| Lux window closed (`PreToolUse` hook) | The terminal prompt appeared |
| No Lux running (`PreToolUse` hook) | The terminal prompt appeared at once |
| Hook past its time limit (`PreToolUse` hook) | The terminal prompt appeared and the window closed |

A `PreToolUse` hook also answers questions, but hides the terminal prompt while
it waits. Use `PermissionRequest`.

## Does Claude use its question tool?

Four everyday prompts, three rounds each, Haiku 5.5 and Opus 5.6. A question
typed as plain text never reaches a hook.

| Set-up | Asked with the tool | Typed as text | Did not finish |
|---|---|---|---|
| Nothing | 16 of 24 (Opus 11 of 12, Haiku 5 of 12) | 7 | 1 |
| Rule added by a `SessionStart` hook | 23 of 24 | 0 | 1 |
| `Stop` hook that sends a typed question back once (one round) | 7 of 8 | 0 | 1 |

The unfinished runs waited on a permission prompt in round one. Later rounds
gave the sessions read-only tools. The sessions were new and short; a long
session, where the rule is far back, was not tested.

## Not tested

- A question with several parts, several choices, or typed text.
- Two sessions waiting at once.
- Auto mode, plan approval, and subagents.
- OpenCode and Pi. Their documentation describes what is needed.

## Run it

```bash
uv run --extra display python -m tools.demo_stack --state .tmp/ask.json start
uv run --extra display python spikes/needs-you/run.py <empty dir> both allow deny
uv run --extra display python spikes/needs-you/uptake.py <empty dir> plain start
```

`run.py` clicks at fixed positions, so start it on an empty demo Lux.
