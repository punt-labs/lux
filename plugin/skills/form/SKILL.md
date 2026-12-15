---
name: form
description: >
  Ask the user to fill in a form in the Lux window and read back the answers.
  Use when the user asks you to "show a form", "ask me with fields", "collect
  input", "get these settings from me", or when you need several typed answers,
  a choice and a yes/no at once. Covers subscribing, showing the form, waiting
  for Submit with one call, reading the answers, and ending the frame.
allowed-tools:
  - mcp__plugin_lux_lux__topic_subscribe
  - mcp__plugin_lux_lux__scene_show
  - mcp__plugin_lux_lux__topic_recv
  - mcp__plugin_lux_lux__scene_inspect
  - mcp__plugin_lux_lux__scene_ls
  - mcp__plugin_lux_lux__frame_end
  - mcp__plugin_lux-dev_lux__topic_subscribe
  - mcp__plugin_lux-dev_lux__scene_show
  - mcp__plugin_lux-dev_lux__topic_recv
  - mcp__plugin_lux-dev_lux__scene_inspect
  - mcp__plugin_lux-dev_lux__scene_ls
  - mcp__plugin_lux-dev_lux__frame_end
  - mcp__lux__topic_subscribe
  - mcp__lux__scene_show
  - mcp__lux__topic_recv
  - mcp__lux__scene_inspect
  - mcp__lux__scene_ls
  - mcp__lux__frame_end
---

# /lux:form — Ask the User With a Form

A form is `input_text`, `combo` and `checkbox` fields plus a Submit `button` that
publishes a topic. You subscribe first, show the form, wait once for Submit, read
the answers from the Hub, and end the frame.

## Step 1: Subscribe before you show

Subscribe to the Submit topic so no click is missed. Pick a topic name of your
own that does not start with `lux.`:

```text
topic_subscribe(topic="form.submit")
```

## Step 2: Show the form

Give every field a stable `id`; you read the answers by those ids. Declare the
Submit button's `publish` as a mapping with a `topic`:

```text
scene_show(
  scene_id="settings-form",
  title="Settings",
  frame_id="settings-form",
  elements=[
    {"kind": "input_text", "id": "name", "label": "Name"},
    {"kind": "combo", "id": "env", "items": ["dev", "staging", "prod"]},
    {"kind": "checkbox", "id": "notify", "label": "Notify me"},
    {"kind": "button", "id": "submit", "label": "Submit",
     "publish": {"topic": "form.submit"}}
  ])
```

## Step 3: Wait for Submit with one call

```text
topic_recv(timeout_seconds=60)
```

The call returns the moment the user clicks Submit, as
`event:form.submit:{}`. It returns `none` when nothing came within
`timeout_seconds` (0 to 60; a value outside that is an error). Decide what to do
with each result:

- **The topic is your Submit topic.** The form was submitted. Go to Step 4.
- **Any other topic** (a menu click on `lux.menu`, another app's event): handle
  it or note it, then call `topic_recv` again.
- **`none`.** Nobody clicked in time. Check the form is still on screen with
  `scene_ls`: if your `scene_id` (listed as `local_id`) is missing from it, the user closed the
  form instead of submitting. Stop waiting and treat it as cancelled. If it is
  still listed, call `topic_recv` again, or tell the user you are still waiting.
- **An error that the session ended.** The Hub dropped your session, between
  calls or while you waited, and with it your subscription. Call `scene_ls`.
  If your form is still listed, subscribing again is enough: its Submit reaches
  the new subscription, so wait again. If you mean to clear the form or show it
  again, read its fields with `scene_inspect` first, because showing a form again
  resets every field. If the form is not listed, its answers are lost
  (`scene_inspect` reads the same scenes as `scene_ls`, so it cannot read them
  either): subscribe again and show the form again.

Closing the form removes it from the Hub and publishes no topic, so `scene_ls` is
the only way to notice it. Without `timeout_seconds` the call never waits and
returns `none` for an empty inbox.

## Step 4: Read the answers

The Submit event carries only what the button declared, which is empty above.
Read the answers from the Hub's copy of the form:

```text
scene_inspect(scene_id="settings-form")
```

Each field's current state is in its `resolved_props`:

| Field | Answer is in |
|-------|-------------|
| `input_text` | `value`, the typed text |
| `checkbox` | `value`, true or false |
| `combo` | `selected`, the index into `items` (so `items[selected]` is the choice) |

Read answers with `scene_inspect`, not `display_info(part="state")`. The Hub holds
the authoritative field values; the Display's state snapshot is a curated, facts-only
view of the window and does not carry them.

## Step 5: End the frame

```text
frame_end(frame_id="settings-form")
```

This closes the form the way its close button does. Do it once you have the
answers, so the user sees the form is done.

## Gotchas

- Subscribe before `scene_show`, or a fast Submit can arrive before anyone is listening.
- One `topic_recv` returns one event, and it may not be the one you want: check
  the topic and call it again for any other.
- A wait longer than 60 seconds is refused; repeat the call instead.
- A `topic_recv` you cancel and repeat loses nothing: the new call gets the event the cancelled one would have returned.
- A scene you replace with the same `scene_id` resets every field.
