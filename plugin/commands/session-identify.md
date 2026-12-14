---
description: "Declare who this session is so the Hub attributes the UI it installs"
argument-hint: "<kind> <name> [repo=<path>] [agent=<handle>] [host=<host>]"
allowed-tools: ["mcp__plugin_lux_lux__session_identify", "mcp__plugin_lux-dev_lux__session_identify", "mcp__lux__session_identify"]
---

# /lux:session-identify

Declare this session's identity. `kind` is one of `mcp-session`, `cli`, or `app`; `name` is the label introspection shows.

## Usage

- `/lux:session-identify mcp-session my-session` — identify as an MCP session named `my-session`
- `/lux:session-identify mcp-session my-session repo=/path/to/project agent=claude` — with a repository and an agent handle

## Implementation

Parse `$ARGUMENTS` as `kind`, `name`, then optional `repo=`, `agent=` and `host=` values. Call the `session_identify` MCP tool with them and report the result verbatim (`identified:<name>` on success).
