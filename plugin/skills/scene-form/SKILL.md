---
name: scene-form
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
  - mcp__plugin_lux_lux__topic_unsubscribe
  - mcp__plugin_lux_lux__frame_end
  - mcp__plugin_lux-dev_lux__topic_subscribe
  - mcp__plugin_lux-dev_lux__scene_show
  - mcp__plugin_lux-dev_lux__topic_recv
  - mcp__plugin_lux-dev_lux__scene_inspect
  - mcp__plugin_lux-dev_lux__topic_unsubscribe
  - mcp__plugin_lux-dev_lux__frame_end
  - mcp__lux__topic_subscribe
  - mcp__lux__scene_show
  - mcp__lux__topic_recv
  - mcp__lux__scene_inspect
  - mcp__lux__topic_unsubscribe
  - mcp__lux__frame_end
---

# /lux:scene-form — Ask the User With a Form

A form is `input_text`, `combo` and `checkbox` fields plus a Submit `button` that
publishes a topic. You pick a topic that belongs to this one form, subscribe, show
the form, wait for Submit, read the answers from the Hub, end the frame and
unsubscribe.

## Step 1: Pick a topic for this form, then subscribe before you show

Make the Submit topic unique to this form instance: `form.submit.` plus a random
suffix you generate now (for example 8 hex characters). Call it `<topic>` below.
Never reuse one topic across forms: a Submit click can stay queued after its form
is over, and a shared topic would let it complete the next form. The name must not
start with `lux.`.

```text
topic_subscribe(topic="form.submit.<random>")
```

## Step 2: Show the form

Give every field a stable `id`; you read the answers by those ids. Declare the
Submit button's `publish` as a mapping with the topic and a payload naming this
form's scene and button, so a received event can be checked against this form:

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
     "publish": {"topic": "form.submit.<random>",
                 "payload": {"scene_id": "settings-form", "element_id": "submit"}}}
  ])
```

## Step 3: Wait for Submit with one call

```text
topic_recv(timeout_seconds=60)
```

The call returns the moment the user clicks Submit, as
`event:form.submit.<random>:{"scene_id": "settings-form", "element_id": "submit"}`.
It returns `none` when nothing came within `timeout_seconds` (0 to 60; a value
outside that is an error). Decide what to do with each result:

- **Your topic, and the payload's `scene_id` and `element_id` are this form's.**
  The form was submitted. Go to Step 4.
- **Anything else** (an older form's topic, a mismatched payload, a menu click on
  `lux.menu`, another app's event): ignore or handle it, then call `topic_recv`
  again. A stale Submit click must never complete this form.
- **`none`.** Nobody clicked in time. Check the form is still on screen with
  `scene_inspect(scene_id="settings-form")`, which reads only scenes your own
  session showed: `not_found` means the user closed the form instead of
  submitting. Stop waiting, call `topic_unsubscribe(topic="form.submit.<random>")` and treat it as cancelled. If it
  returns the form, call `topic_recv` again, or tell the user you are still
  waiting.
- **An error that the session ended.** The Hub dropped your session, between
  calls or while you waited, and with it your subscription and its queued events.
  Call `scene_inspect(scene_id="settings-form")`. If it returns the form, the user
  may already have clicked Submit and that click is gone: the close discarded it.
  Read the fields from the result and either use them or ask the user to press
  Submit again. If you ask, subscribe again to the same topic first, so the new
  click reaches the new subscription, then wait. Read the fields before you clear
  or show the form again, because showing a form again resets every field. If
  `scene_inspect` is `not_found`, the form and its answers are lost: pick a new
  topic, subscribe and show the form again.

Closing the form removes it from the Hub and publishes no topic, so
`scene_inspect` is the only way to notice it. Without `timeout_seconds` the call
never waits and returns `none` for an empty inbox.

## Step 4: Read the answers

The Submit event carries only the payload the button declared. Read the answers
from the Hub's copy of the form:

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

## Step 5: End the frame and unsubscribe

```text
frame_end(frame_id="settings-form")
topic_unsubscribe(topic="form.submit.<random>")
```

`frame_end` closes the form the way its close button does. Do both once you have
the answers, and also when the form was cancelled or you gave up waiting, so a
later click on this form reaches no subscription.

Unsubscribing does not clear events already queued: a second Submit click that
arrived before you unsubscribed is still in your inbox. That is why Step 3
checks the topic and the payload on every event, and why the next form uses a
new topic.

## Gotchas

- Subscribe before `scene_show`, or a fast Submit can arrive before anyone is listening.
- One `topic_recv` returns one event, and it may not be the one you want: check
  the topic and the payload, and call it again for any other.
- A wait longer than 60 seconds is refused; repeat the call instead.
- A `topic_recv` you cancel and repeat loses nothing: the new call gets the event the cancelled one would have returned.
  The inbox is bounded: when a cancelled wait hands an event back to a full
  inbox, the newest queued event is dropped to make room, even one an earlier
  cancelled wait handed back. The event handed back is never the one dropped.
- A scene you replace with the same `scene_id` resets every field.
- `scene_id` is yours alone: another session may show a form with the same name,
  and `scene_inspect` never reads it.
