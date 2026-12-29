---
description: "Take the next business event waiting for this session"
argument-hint: ""
allowed-tools: ["mcp__plugin_lux_lux__topic_recv", "mcp__plugin_lux-dev_lux__topic_recv", "mcp__lux__topic_recv"]
---

# /lux:topic-recv

Take the next event waiting for this session: an app event on a subscribed topic, a menu selection on the reserved `lux.menu` topic, or `lux.frame` when the user closed a window you showed with `frame_end_action: owner`. Never blocks.

## Usage

- `/lux:topic-recv` — print `event:<topic>:<json-payload>`, or `none` when the inbox is empty

## Implementation

Call the `topic_recv` MCP tool with no arguments and report the result verbatim.

An error that the session ended means the Hub dropped this session, so its subscriptions and menus are gone. The same error comes from a session that never subscribed and never called `menu_set`. Subscribe and call `menu_set` again as needed, then call `topic_recv` again.
