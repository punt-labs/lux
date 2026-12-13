---
description: "Register the service this session serves, keyed by its host"
argument-hint: "<service>"
allowed-tools: ["mcp__plugin_lux_lux__service_register", "mcp__plugin_lux-dev_lux__service_register", "mcp__lux__service_register"]
---

# /lux:service-register

Register the service this session answers requests for. The caller must have identified itself and hold a listen connection; the registration ends with that connection.

## Usage

- `/lux:service-register music` — serve the `music` service on this host

## Implementation

Parse `$ARGUMENTS` as the service name. Call the `service_register` MCP tool with `service` and report the result verbatim (`registered:<service>` on success).
