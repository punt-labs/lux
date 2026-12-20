---
description: "List the display's frames and where each is shown"
argument-hint: ""
allowed-tools: ["mcp__plugin_lux_lux__frame_ls", "mcp__plugin_lux-dev_lux__frame_ls", "mcp__lux__frame_ls"]
---

# /lux:frame-ls

List the display's frames and whether each is on screen or docked. A docked frame keeps its content.

## Usage

- `/lux:frame-ls` — print every frame and its visibility

## Implementation

Call the `frame_ls` MCP tool with no arguments and report the result verbatim.
