# Lux

> An opinionated, Hyprland-inspired distributed display system that integrates distributed hosts, applications, and agents into collaborative Rooms with shared blackboards.

[![License](https://img.shields.io/github/license/punt-labs/lux)](LICENSE)
[![CI](https://img.shields.io/github/actions/workflow/status/punt-labs/lux/test.yml?label=CI)](https://github.com/punt-labs/lux/actions/workflows/test.yml)
[![PyPI](https://img.shields.io/pypi/v/punt-lux)](https://pypi.org/project/punt-lux/)
[![Python](https://img.shields.io/pypi/pyversions/punt-lux)](https://pypi.org/project/punt-lux/)
[![Working Backwards](https://img.shields.io/badge/Working_Backwards-hypothesis-lightgrey)](prfaq.pdf)

Lux is a desktop workspace that puts coding agent terminals, files, and
tools together in Rooms. Agents can use Lux as a blackboard: they can show
you plans, charts, or tables and use interactive controls to get your input.
The agents and the Lux Display can run on the same machine or on different
machines.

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
on PATH. The [one-host guide](docs/setup-one-host.md) covers
[Claude Code](docs/setup-one-host.md#claude-code), [OpenCode](docs/setup-one-host.md#opencode),
and [Pi](docs/setup-one-host.md#pi).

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

If the installer detected no agent host, it installed the Hub but skipped the
Display. From your graphical desktop session, install the Display before
running the checks:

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
- **Tiled frames** --- arrange scenes and terminals without overlapping them.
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
| `lux scene show` | Sends a scene to the Hub for the Display to draw. |
| `lux terminal install` | Registers and starts the terminal service so you can open shells from the Display. |
| `lux enable` / `lux disable` | Enables or disables Lux for the current project. |

See the [command and tool reference](docs/reference.md) for arguments and examples.

## Setup

| Scenario | What Runs Where | Guide |
|---|---|---|
| One host | Display, agents, and optional terminals on one computer. Uses the published installer. | [One Host](docs/setup-one-host.md) |
| LAN with SSH | Display on your desktop; agents on the second host. Use a published SSH socket tunnel or evaluate direct enrollment from matching source builds. | [LAN With SSH](docs/setup-lan-ssh.md) |
| Tailscale | Display and agents on separate tailnet devices. The direct enrollment guide uses matching source builds and covers SSH and console access. | [Tailscale With SSH or Console](docs/setup-tailscale.md) |

## How It Works

```text
Agents and applets <-> Lux Hub <-> Lux Display (your screen)
                          ^
                          |
                    Terminal service
```

The Hub runs on the machine where agents and shells run. The Display draws
their scenes and routes input back through the Hub. A single Display can
connect to more than one Hub, and the terminal service keeps shells running
independently of the Display.

## How Lux Compares

[herdr](https://github.com/ogulcancelik/herdr) arranges agents in terminal panes
and shows when they are working or waiting. It works from a terminal over SSH.
Lux requires a graphical desktop for its Display and puts charts, tables,
and controls beside its terminal panes.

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
[Docs Guide](docs/README.md) |
[Privacy](PRIVACY.md) |
[Contributing](CONTRIBUTING.md) |
[Changelog](CHANGELOG.md)

## License

MIT
