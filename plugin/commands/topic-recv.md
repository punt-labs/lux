---
description: "Take the next business event waiting for this session"
argument-hint: ""
allowed-tools: ["mcp__plugin_lux_lux__topic_recv", "mcp__plugin_lux-dev_lux__topic_recv", "mcp__lux__topic_recv"]
---

# /lux:topic-recv

Take the next event waiting for this session: an app event on a subscribed topic, or a menu selection on the reserved `lux.menu` topic. Never blocks.

## Usage

- `/lux:topic-recv` — print `event:<topic>:<json-payload>`, or `none` when the inbox is empty

## Implementation

Call the `topic_recv` MCP tool with no arguments and report the result verbatim.
