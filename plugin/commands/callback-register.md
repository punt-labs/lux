---
description: "Register a menu callback until this session's lease ends"
argument-hint: "<callback_id> <label>"
allowed-tools: ["mcp__plugin_lux_lux__callback_register", "mcp__plugin_lux-dev_lux__callback_register", "mcp__lux__callback_register"]
---

# /lux:callback-register

Register a menu callback for this session. The registration ends with the session's lease. The session must have identified itself first.

## Usage

- `/lux:callback-register run_btn "Run tests"` — register callback `run_btn` with the label `Run tests`

## Implementation

Parse `$ARGUMENTS` as the callback id, then the label (the rest of the line). Call the `callback_register` MCP tool with `callback_id` and `label` and report the result verbatim (`registered:<callback_id>` on success).
