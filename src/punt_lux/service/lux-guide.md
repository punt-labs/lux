# Using Lux

Lux is a visual surface for this project. Use it for tables, plots, dashboards
and interactive controls when the user wants to see or interact with the result.
Use the Lux skills for common layouts rather than rebuilding them from scratch.

- Run `/lux` to check repo integration and the personal display preference.
- Run `/lux enable` or `/lux disable` to change your checkout's integration.
  Pass `project` only when changing the team's policy in a reviewed change.
- To change your display preference, run `lux display mode on|off --repo <path>`.
  It does not change repo integration. `off` does not close the window: also
  call the `scene_clear_all` tool to dismiss it.
- If enabled but the window is unavailable, run `lux doctor`. Do not register
  or poll for clicks on applet-owned menus; their applets handle those clicks.
- The window may be on another machine. `luxd` here reaches it through an SSH
  tunnel that forwards the window's Unix socket to the path `lux display
  status` prints; `lux display link` shows whether it is connected. In that
  setup, never start a window on the agent machine (`lux display start` or
  `install`): it holds the same path and blocks the tunnel. Setup and
  troubleshooting:
  <https://github.com/punt-labs/lux/blob/main/docs/guide-remote-display.md>.
