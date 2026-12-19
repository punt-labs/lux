---
name: scene-log
description: >
  Show a log in the Lux window: coloured by level, filtered as the user types,
  fast at 10,000 lines or more, and following the newest line as lines are
  appended. Use when the user asks to "show the log", "tail", "watch the
  output", "show errors", "view the logs", or "follow" a file, a command's output
  or a service's log. Also triggered by "log viewer" and "show log lines".
allowed-tools:
  - mcp__plugin_lux_lux__scene_show
  - mcp__plugin_lux_lux__scene_update
  - mcp__plugin_lux-dev_lux__scene_show
  - mcp__plugin_lux-dev_lux__scene_update
  - mcp__lux__scene_show
  - mcp__lux__scene_update
---

# /lux:scene-log — A Log You Filter and Follow

Show a log with a `log` element in `scene_show`, then add lines with
`scene_update`. The Display draws only the lines in view, so a long log scrolls
smoothly. ERROR lines are red, WARNING lines amber and DEBUG lines grey. The box
above the lines filters as the user types; the dropdown beside it hides levels
below the one chosen.

## Phase 1: Gather the Lines

Determine the source from `$ARGUMENTS` and the conversation: a file, a command's
output or a service's log. Read the lines. If the request is vague ("show the
log"), ask which log.

Give each line a `level`: `"debug"`, `"info"`, `"warning"` or `"error"`. Map the
source's names to these (`WARN` to `"warning"`, `FATAL` and `CRITICAL` to
`"error"`, `TRACE` to `"debug"`). A line with no level is `"info"`; pass it as a
bare string.

## Phase 2: Show the Log

Call `scene_show` once with the `log` as the scene's root element. Keep it at the
top level of the scene: an append to a log nested in a container also re-encodes
the container around it (about 11 ms at 50,000 lines, against 1 ms at the scene
root).

```python
scene_show(
    scene_id="app-log",
    elements=[
        {
            "kind": "log",
            "id": "log",
            "lines": [
                {"level": "info", "text": "12:00:01 server started"},
                {"level": "warning", "text": "12:00:07 slow query 1.9s"},
                {"level": "error", "text": "12:00:09 connection refused"},
            ],
        }
    ],
    frame_title="App log",
)
```

Options: `follow` (default `true`) keeps the view at the newest line until the user
scrolls up, and resumes when they scroll back to the bottom. `max_lines` (default
50000) drops the oldest lines once the log is longer.

## Phase 3: Append

For lines that arrive later, call `scene_update` with `append_lines`. It carries
only the new lines; never resend the log.

```python
scene_update(
    scene_id="app-log",
    patches=[
        {
            "id": "log",
            "set": {
                "append_lines": [
                    {"level": "error", "text": "12:00:11 retry 2 failed"},
                    {"level": "info", "text": "12:00:12 retry 3 ok"},
                ]
            },
        }
    ],
)
```

Several `append_lines` for one log in one `patches` list are all added, in order.
Batch lines that arrive close together rather than sending one update per line.

To replace the whole log, set `lines` instead of `append_lines`.

## Phase 4: Tell the User

- Type in the filter box to narrow the lines; the choice stays on the Display.
- Pick a level in the dropdown to hide quieter lines.
- Scroll up to stop following; scroll to the bottom to follow again.

`scene_show` and `scene_update` return `shown:<scene_id>` when the Hub accepts
them, and raise an error when it does not.
