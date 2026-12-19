---
description: "Turn Lux integration on or off, or show its status"
argument-hint: "enable [project|local] | disable [project|local]"
allowed-tools: ["Bash", "mcp__plugin_lux_lux__enablement", "mcp__plugin_lux_lux__status", "mcp__plugin_lux-dev_lux__enablement", "mcp__plugin_lux-dev_lux__status", "mcp__lux__enablement", "mcp__lux__status"]
---

# /lux command

Configure Lux integration for the invoking checkout, including a linked Git
worktree.

## Usage

- `/lux enable [project|local]` — enable repository integration
- `/lux disable [project|local]` — disable repository integration
- `/lux` — show repository integration and the display preference

## Implementation

Parse `$ARGUMENTS`. Run `git rev-parse --show-toplevel` from the session's working
directory to resolve `<repo>` to the invoking checkout. Do not use the daemon's
working directory. Always pass its absolute path, safely quoted in Bash.

For `enable` or `disable`, call the `enablement` MCP tool with `repo="<repo>"`,
`action="enable"` or `action="disable"` and `scope="local"` unless the user
explicitly says `project`. An explicit `--refresh`, `--clear-opt-out`, or
`--opt-out` maps to the corresponding boolean tool parameter. Report the
result; do not commit changes for the user.

### No argument

Call `status` with `repo="<repo>"` and report its two lines.

### Unrecognized argument

Any other argument, `y` and `n` included, is refused. Say:

> `/lux <arg>` is not a /lux argument; /lux takes enable, disable, or nothing. To change your display preference run `lux display mode on|off --repo <repo>`.

Then call `status` with `repo="<repo>"` and report its two lines.
