---
description: "Report whether Lux is enabled for a repository and the personal display preference"
argument-hint: "<repo>"
allowed-tools: ["mcp__plugin_lux_lux__status", "mcp__plugin_lux-dev_lux__status", "mcp__lux__status"]
---

# /lux:status

Report what decides Lux integration for a repository, and the personal display preference.

## Usage

- `/lux:status /path/to/repo` — integration state and display preference for that checkout

## Implementation

Parse `$ARGUMENTS` as the absolute path of the repository (default: the current project root). Call the `status` MCP tool with `repo` and report the result verbatim.
