---
description: "List the display's frames and where each is shown"
argument-hint: ""
allowed-tools: ["mcp__plugin_lux_lux__list_frames", "mcp__plugin_lux-dev_lux__list_frames", "mcp__lux__list_frames"]
---

# /lux:list-frames

List the display's frames and whether each is on screen or docked. A docked frame keeps its content.

## Usage

- `/lux:list-frames` — print every frame and its visibility

## Implementation

Call the `list_frames` MCP tool with no arguments and report the result verbatim.
