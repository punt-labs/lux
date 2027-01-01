# Lux

> An opinionated, Hyprland inspired display system that integrates distributed hosts, applications, and agents into collaborative Rooms with shared blackboards.

[![License](https://img.shields.io/github/license/punt-labs/lux)](LICENSE)
[![CI](https://img.shields.io/github/actions/workflow/status/punt-labs/lux/test.yml?label=CI)](https://github.com/punt-labs/lux/actions/workflows/test.yml)
[![SonarQube Quality Gate](https://sonarqube.us/api/project_badges/measure?project=punt-labs_lux&metric=alert_status)](https://sonarqube.us/dashboard?id=punt-labs_lux)
[![PyPI](https://img.shields.io/pypi/v/punt-lux)](https://pypi.org/project/punt-lux/)
[![Python](https://img.shields.io/pypi/pyversions/punt-lux)](https://pypi.org/project/punt-lux/)
[![Go 1.26.1](https://img.shields.io/badge/Go-1.26.1-00ADD8?logo=go)](packages/lux-trust/go.mod)
[![Working Backwards](https://img.shields.io/badge/Working_Backwards-hypothesis-lightgrey)](prfaq.pdf)

Lux puts coding agents, shells, files, and apps together in Rooms in one
graphical window. An agent can put a plan, table, or chart on the blackboard,
then ask you to make a choice or fill out a form there. Agents can run on
your desktop or on other machines; their work can appear in the same Lux
Display.

**Platforms:** macOS, Linux

**Stage:** alpha

![Dark Lux Development Room with Claude Code and OpenCode above Lux Files and a two-column pull request board](docs/assets/overview.png)

In the Development Room, Claude Code and OpenCode inspect Lux code while
Lux Files shows the repository and a board groups real Lux pull requests
into **Open** and **Merged** columns.

## Quick Start

```bash
curl -fsSL https://raw.githubusercontent.com/punt-labs/lux/2445fe36/install.sh | sh
```

Run this on the computer with your screen. The installer detects agent hosts
on PATH. For [Claude Code](docs/setup-one-host.md#claude-code), run
`lux enable` in your project and open Claude Code there. For
[OpenCode](docs/setup-one-host.md#opencode), run `/lux/enable` in the
conversation. Then ask your agent to show a table in Lux.

For [Pi](docs/setup-one-host.md#pi) and [Devin](plugins/README.md), see the
plugin guides for what your Lux build supports and how to connect.

<details>
<summary>Manual Install</summary>

Download the same pinned installer and read it before running it:

```bash
curl -fsSL https://raw.githubusercontent.com/punt-labs/lux/2445fe36/install.sh -o install.sh
```

```bash
less install.sh
```

```bash
sh install.sh
```

</details>

<details>
<summary>Verify the Installation</summary>

If the installer detected no agent host, or you chose `--plugins none`,
it installed the Hub but skipped the Display. From your graphical desktop
session, install the Display before running the checks:

```bash
lux display install
```

Check the installation. The default also checks Claude Code; use the
[host-specific checks](docs/setup-one-host.md#verify-lux) for other setups.

```bash
lux doctor
```

If you just installed the Display, wait for the window to open before pinging.

```bash
lux ping
```

Open a scene without starting an agent. Look for **Hello from Lux** in the Display.

```bash
lux scene show hello-lux '{"title":"Hello from Lux","elements":[{"kind":"text","id":"hello","content":"The Display is working."}]}'
```

</details>

## Features

- **Terminals** --- run shells beside scenes; closing the Display does not stop the shells.
- **Live scenes** --- show charts, Markdown, tables, and forms that programs can update.
- **Interactive controls** --- send button clicks, form input, and row selections back to clients.
- **Searchable tables** --- filter rows and open row details when the scene includes them.
- **Rooms and frames** --- switch between named workspaces. Tile, float, or dock frames, and move them between Rooms.
- **Applets** --- browse repositories with Lux Files or use tools such as the Vox player without involving an agent.
- **Themes** --- use Dark or Light across scenes and terminals.

## What It Looks Like

The Tools Room in the same workspace runs `btop` and `lazygit` side by side.
The Vox Music Player floats over `lazygit` and shows the current album
and track list during playback.

![Dark Lux Tools Room with btop on the left, lazygit on the right, and the floating Vox player showing Night Drive and its track list](docs/assets/terminal.png)

The Development Room in Light, with both agent terminals, Lux Files, and the
pull request board.

![Light Lux Development Room with Claude Code and OpenCode above Lux Files and the Open and Merged pull request columns](docs/assets/light-theme.png)

Other tools can draw their own scenes. For example, [Vox](https://github.com/punt-labs/vox)
can show voice settings, and [z-spec](https://github.com/punt-labs/z-spec) can show a tutorial.

## Commands

| Command | What It Does |
|---|---|
| `lux doctor` | Checks the installation and the selected agent integration. |
| `lux ping` | Checks whether the Display responds. |
| `lux display link` | Reports whether the Hub is connected to a Display. |
| `lux session room` | Shows your Room and the participants known to your local Hub. |
| `lux scene show` | Sends a scene to the Hub for the Display to draw. |
| `lux terminal install` | Registers and starts the terminal service so you can open shells from the Display. |
| `lux enable` / `lux disable` | Turns Lux on or off for the current checkout by default. |

See the [command and tool reference](docs/reference.md) for arguments and examples.

### Check your Room

Run `lux session room` from a Lux terminal, even before you open a panel.
For JSON, use `lux session room --json`. Programs can call `GET /room` with
their usual Lux identity headers or use `await client.session.room()`.
Agents can call the `room_status` MCP tool. The `local` list covers the Hub
you contacted. A client outside a Room gets `room_id: null` and an empty list.

Moving a terminal moves its writer. Switching the Room on screen only
changes your view. Dock the terminal and the writer leaves the Room. Dock
just an output panel and the panel keeps its Room. An outside client's
window gains a place when you explicitly move or undock it. Each Files
window has its own context.

The Display saves permanent Room IDs and a separate `layout_id` in
`~/.punt-labs/lux/rooms.json`. A Room number is a shortcut. Reusing the
number cannot restore another Room's records. If the Hub disconnects, you
can still move or dock a retained terminal. The latest placement applies
when the Hub returns. Closing that terminal requests the end of that exact
shell on reconnect. Dock it instead if you want to keep the shell running.

If a placement cannot be saved, Room access pauses until the Display
confirms the save. Check disk space and write access to the Lux directory.
If you replaced the layout file while Lux was running, reopen the Display
to load it. For writing shared content the Hub must also identify the
process that owns the local connection. It uses `lsof` and the process
start time. An unavailable or ambiguous process identity prevents a write.

These changes use **Hub/Display protocol 0.21**. All Hubs connected to a
Display need matching builds. The changes are unreleased. No deployment or
upgrade is part of this change.

## Setup

| Scenario | What Runs Where | Guide |
|---|---|---|
| One host | Display, agents, and optional terminals on one computer. Uses the published installer. | [One Host](docs/setup-one-host.md) |
| LAN with SSH | Display on your desktop; agents on the second host. Use a published SSH socket tunnel or evaluate direct enrollment from matching source builds. | [LAN With SSH](docs/setup-lan-ssh.md) |
| Tailscale | Display and agents on separate tailnet devices. The direct enrollment guide uses matching source builds and covers SSH and console access. | [Tailscale With SSH or Console](docs/setup-tailscale.md) |

The pinned installer does not include `lux-trust`, the Go tool used to pair
hosts for direct Hub-to-Display connections. The LAN guide explains how to
build it from source.

## How It Works

```text
Agents and applets <-> Lux Hub <-> Lux Display (your screen)
                          ^
                          |
                    Terminal service
```

The Hub (`luxd-hub`) owns the scenes sent by agents and apps on its host. The
Display (`luxd-display`) draws them and sends input back to the owning Hub.
The terminal service (`luxd-pty`) keeps shells running even when the Display
closes. The `lux` CLI talks to the Hub.

One Display can show work from several Hubs. Multiple Displays are supported;
running two full Lux installations under the same OS user account is not.
See the [remote Display guide](docs/guide-remote-display.md) for connection
options.

## Build With Lux

- **Agents** use the Hub's MCP endpoint at `http://127.0.0.1:8430/mcp`.
  For tools such as `scene_show` and `scene_update`, see the
  [command and tool reference](docs/reference.md#for-agents-and-programs).
- **Programs** can use the Hub's HTTP API (such as `/scenes`) or the
  [Python client](docs/library.md) from `punt-lux-client`. Applets keep a
  connection open to receive interactions without waiting for an agent turn.

The [Python workspace](docs/workspace.md) includes `punt-lux` (CLI and
daemons), `punt-lux-client` (headless SDK), `punt-service` (service
management), and `punt-lux-files` (the repository browser, `lux-files`).
The optional `lux-test` applet is available from source.

## How Lux Compares

[Superlogical Rex](https://www.superlogical.com/rex) is a terminal for working
across machines, and [herdr](https://github.com/ogulcancelik/herdr) organizes
agent sessions in terminal panes. Lux also runs terminals, but its graphical
Display brings terminals and interactive agent output from multiple hosts
into the same Rooms. Its keyboard-driven tiling takes its cues from
[Omarchy](https://omarchy.org/) and [Hyprland](https://hypr.land/).

[MCP Apps](https://blog.modelcontextprotocol.io/posts/2026-01-26-mcp-apps/)
embed interactive web interfaces in a compatible agent host. Lux instead
renders scene elements in a separate desktop window that several clients can share.

## Acknowledgements

Lux draws with [Dear ImGui](https://github.com/ocornut/imgui) through
[imgui-bundle](https://github.com/pthom/imgui_bundle). It uses
[FastMCP](https://github.com/jlowin/fastmcp) for its MCP server.

## Documentation

[One-Host Setup](docs/setup-one-host.md) |
[LAN Setup With SSH](docs/setup-lan-ssh.md) |
[Tailscale Setup](docs/setup-tailscale.md) |
[User Guide](docs/user-guide.md) |
[Command and Tool Reference](docs/reference.md) |
[Python Library Guide](docs/library.md) |
[Docs Guide](docs/README.md) |
[Privacy](PRIVACY.md) |
[Contributing](CONTRIBUTING.md) |
[Changelog](CHANGELOG.md)

## License

[MIT](LICENSE)
