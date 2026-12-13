---
description: "List which hosts serve which services"
argument-hint: ""
allowed-tools: ["mcp__plugin_lux_lux__service_ls", "mcp__plugin_lux-dev_lux__service_ls", "mcp__lux__service_ls"]
---

# /lux:service-ls

List which hosts serve which services, one `<service> <host>` line per registration.

## Usage

- `/lux:service-ls` — print the registrations, or `no services registered`

## Implementation

Call the `service_ls` MCP tool with no arguments and report the result verbatim.
