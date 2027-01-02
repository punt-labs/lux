---
description: "List frames and publishers in the current Room"
argument-hint: ""
allowed-tools: ["mcp__plugin_lux_lux__frame_ls", "mcp__plugin_lux-dev_lux__frame_ls", "mcp__lux__frame_ls"]
---

# /lux:frame-ls

List frames in the current Room, including minimized output. Use a listed ID with
`frame_inspect` to read public data from that showing.

## Usage

- `/lux:frame-ls` — print the current Room's frames and their publishers

## Implementation

Call the `frame_ls` MCP tool with no arguments and report the result verbatim.
