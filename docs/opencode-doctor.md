# Diagnose Lux in OpenCode

Run `lux doctor --host opencode` in the affected checkout. This selects
OpenCode independently of Claude Code. Use `--host both` for both integrations,
or `--host none` for local CLI and Display checks. The default is `claude`.

`lux doctor --host opencode --json` returns `passed`, `failed` and `checks`.
Each check has a `status` (`ok`, `fail` or `info`), `message` and `required`
flag. A required failure sets exit status 1. `--quiet` preserves JSON.

For a managed installation, the registered directory must resolve to the
version and archive digest named by the wheel. The discovery link must match
the installer receipt. This verifies the path, not every extracted file.
For a manual registration, verify its source with `opencode plugin list`.

The probe reads the OpenCode registry for the current directory. It checks
the plugin version against the CLI, the server, terminal and RPC features,
packaged commands, registered skills, MCP connection and Hub tool catalog.
It opens a temporary connection to the loopback Hub and pings the Display.
Set `LUX_OPENCODE_URL` in both environments to use another port. The doctor
requires plain HTTP on loopback with the exact path `/mcp`, without
credentials, a query string, or a fragment.

- **No plugin:** Use [the release installer](setup-one-host.md#opencode)
  with `sh install.sh --plugins opencode`
  and reload OpenCode. Keep one registration. Remove a manual Lux MCP entry
  only after checking who owns it.
- **Upgrade:** Run the new release's `sh install.sh --plugins opencode`.
  This can restart the Hub and Display. To roll back, use the previous
  OpenCode-compatible release's installer with the same selection.
  To roll back to 0.40.0 or older, first run
  `lux uninstall --plugins opencode`. Those installers do not remove the newer
  link, and OpenCode would find Lux twice.
- **Disabled checkout:** Use `/lux/enable` if you want to opt in. The diagnostic
  does not grant permissions or change activation.
- **Attribution:** Run `/lux/ping` then `/lux/session-ls` in the conversation
  to check the active owner. Permission prompts belong to the conversation.
- **Events:** `/lux/topic-recv` takes one queued event. The diagnostic leaves
  the queue alone. Use Escape to cancel a timed receive.
- **Display closed:** This is an `info` line and does not fail the check,
  because you can close the window at any time. Run `lux display start` to open
  it. A Display that is running but does not answer still fails. Run
  `lux display restart`. A working Hub alone cannot paint a scene.
- **Untested OpenCode release:** This is an `info` line. The registration,
  feature and connection checks still fail if the plugin does not work there.
