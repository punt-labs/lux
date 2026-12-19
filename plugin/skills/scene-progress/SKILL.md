---
name: scene-progress
description: >
  Show a live progress bar in the Lux window for a long-running task, then
  update it in place as each step finishes. Use when the user asks to "show
  progress", "track this task", "display a progress bar", "show build
  progress", or when you are about to run a multi-step job and want the user to
  watch it. Also triggered by "status of the migration" or "how far along is it".
allowed-tools:
  - mcp__plugin_lux_lux__scene_show
  - mcp__plugin_lux_lux__scene_update
  - mcp__plugin_lux_lux__frame_end
  - mcp__plugin_lux-dev_lux__scene_show
  - mcp__plugin_lux-dev_lux__scene_update
  - mcp__plugin_lux-dev_lux__frame_end
  - mcp__lux__scene_show
  - mcp__lux__scene_update
  - mcp__lux__frame_end
---

# /lux:scene-progress — Live Progress Bar

Show the scene once, then patch it per step. Never call `scene_show` again to
move the bar: a re-show replaces the whole scene, while `scene_update` changes
only the fields you name.

## Phase 1: Plan the Steps

Decide the number of steps before starting, from `$ARGUMENTS` and the task:

- Count real units of work (files, phases, tests), not time.
- Each step ends at fraction `completed / total`.
- If the total is unknown, do not guess a percentage; use a text line and omit the bar.

## Phase 2: Show Once

Call `scene_show` once with a text line, the bar at 0, and a status line. Give
every element an explicit `id`; the patches target them.

```python
scene_show(
    scene_id="progress",
    frame_title="Migration",
    elements=[
        {"kind": "text", "id": "title", "content": "Migrating 4 tables"},
        {"kind": "progress", "id": "bar", "fraction": 0.0, "label": "0/4"},
        {"kind": "text", "id": "status", "content": "Starting"},
    ],
)
```

The bar's `label` is drawn centred on the bar, so it stays readable at any
fraction. Without a `label`, the bar shows its percentage.

## Phase 3: Patch Per Step

After each step finishes, send one `scene_update` that sets both `fraction` and
`label` on the bar and the new status line. One call per step; several patches in one call apply together.

```python
scene_update(
    scene_id="progress",
    patches=[
        {"id": "bar", "set": {"fraction": 0.5, "label": "2/4"}},
        {"id": "status", "set": {"content": "Migrated orders, users"}},
    ],
)
```

`fraction` is a number from 0.0 to 1.0. A patch that names an unknown id, or a
bad value, rejects the whole batch and leaves the scene unchanged, so fix the
patch and resend it.

## Phase 4: Finish

When the last step completes, set the bar to 1.0 and write a "done" line in the
same `scene_update`:

```python
scene_update(
    scene_id="progress",
    patches=[
        {"id": "bar", "set": {"fraction": 1.0, "label": "4/4"}},
        {"id": "status", "set": {"content": "Done: 4 tables migrated"}},
    ],
)
```

Leave the frame open after the done line and close it only when the user asks.
The user may want to read the result, and a window that vanishes on its own
loses it. When the user asks, end it with `frame_end` (`frame_id` defaults to the
scene id, here `"progress"`):

```python
frame_end(frame_id="progress")
```

Read the result's `outcome`: `removed` means the frame is closed. On a
`provider_unavailable` error, retry once. Treat `not_found` as already closed.
Report any other result to the user instead of retrying.

## Failure

If the task fails, do not set 1.0. Patch the label and the status line together,
and leave the bar where it stopped:

```python
scene_update(
    scene_id="progress",
    patches=[
        {"id": "bar", "set": {"label": "Failed at 3/4"}},
        {"id": "status", "set": {"content": "Failed: could not migrate audit_log"}},
    ],
)
```

## If the User Closes the Window

The default end action removes the scene when the user closes the frame. The next
`scene_update` then fails as an unknown or inaccessible scene. Stop patching, do
not show the scene again unless the user asks, and report progress in the
conversation instead.

## Reference

Element fields and the patch syntax are in `/lux:elements`.
