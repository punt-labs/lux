---
description: "Show display server metadata, or one part of it: meta, window, theme, state, link, mode"
argument-hint: "[part]"
allowed-tools: ["mcp__plugin_lux_lux__display_info", "mcp__plugin_lux-dev_lux__display_info", "mcp__lux__display_info"]
---

# /lux:display-info

Read display server metadata from luxd — backend, resolution, FPS, PID, uptime. An optional `part` selects one aspect: `meta`, `window`, `theme`, `state`, `link`, or `mode`.

## Usage

- `/lux:display-info` — print the current display info
- `/lux:display-info window` — print only the window part

## Implementation

Parse `$ARGUMENTS` as an optional `part`. Call the `display_info` MCP tool, passing `part` only when one was given. For `mode`, also pass `repo` set to the absolute path of the current project; pass no `repo` for any other part, which refuses it. Report the result verbatim.
