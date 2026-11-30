# lux

> A window where your AI agent can show you things.

[![License](https://img.shields.io/github/license/punt-labs/lux)](LICENSE)
[![CI](https://img.shields.io/github/actions/workflow/status/punt-labs/lux/test.yml?label=CI)](https://github.com/punt-labs/lux/actions/workflows/test.yml)
[![PyPI](https://img.shields.io/pypi/v/punt-lux)](https://pypi.org/project/punt-lux/)
[![Python](https://img.shields.io/pypi/pyversions/punt-lux)](https://pypi.org/project/punt-lux/)
[![Working Backwards](https://img.shields.io/badge/Working%20Backwards-hypothesis-9E9E9E)](prfaq.pdf)

Coding agents such as Claude Code answer in text. Lux gives them a window on
your desktop as well. Ask for a chart, a table you can filter, or a form to
fill in, and the agent draws it in Lux. When you click or type in it, the agent
sees what you did. Other programs can use the same window: in the picture
below, Lux is also showing two terminals, a music player, and a voice control
panel.

**Platforms:** macOS, Linux

**Stage:** alpha

![A Lux window with two terminals, a chart of pull requests made by an agent, a voice control panel, a music player, and the theme menu](docs/assets/overview.png)

## Quick Start

```bash
curl -fsSL https://raw.githubusercontent.com/punt-labs/lux/175b81bc/install.sh | sh
```

Restart Claude Code. The Lux window opens, and from then on you can ask the
agent to show things there.

<details>
<summary>Manual install (if you already have uv)</summary>

Install Lux:

```bash
uv tool install 'punt-lux[display]'
```

Start the background service:

```bash
lux hub install
```

Start the window:

```bash
lux display install
```

Add the Punt Labs plugin marketplace:

```bash
claude plugin marketplace add punt-labs/claude-plugins
```

Install the plugin:

```bash
claude plugin install lux@punt-labs
```

</details>

<details>
<summary>Verify before running</summary>

Download the installer:

```bash
curl -fsSL https://raw.githubusercontent.com/punt-labs/lux/175b81bc/install.sh -o install.sh
```

Print its checksum:

```bash
shasum -a 256 install.sh
```

Read it:

```bash
cat install.sh
```

Run it:

```bash
sh install.sh
```

</details>

<details>
<summary>Homebrew (Apple Silicon Macs)</summary>

```bash
brew install punt-labs/tap/lux
```

Type the `punt-labs/tap/` prefix: `brew install lux` installs a different
program.

</details>

## Features

- **Charts, tables, and forms on request** --- ask the agent to show something and it appears in the window
- **You can answer back** --- buttons, checkboxes, sliders, text fields, and table rows you select all reach the agent
- **Tables you can explore** --- search, filter, and open the details of a row without asking the agent again
- **A tidy desktop** --- each result opens in its own frame; frames can be tabbed, minimized, and closed, and new ones never steal focus
- **Shared by other tools** --- music players, tutorials, and control panels from other programs live in the same window
- **Terminals** --- open a shell in a Lux frame from the menu
- **Nothing lost on restart** --- if the window closes or crashes, everything comes back when it reopens
- **Themes** --- 17 color themes, chosen from the menu

## What It Looks Like

*Claude Code running inside a Lux terminal.*

![Claude Code running in a Lux terminal window](docs/assets/terminal.png)

*Other programs draw their own controls in Lux. vox, a text-to-speech tool, shows its voice settings and a music player. z-spec shows a tutorial with one lesson per tab.*

![Voice control panel with notification, mic, and voice settings](docs/assets/vox-panel.png)

![Music player with play controls and a list of albums](docs/assets/music-player.png)

![Tutorial on Z notation with one tab per lesson](docs/assets/z-spec-tutorial.png)

Everything in these pictures is drawn by Lux. An agent or program sends Lux a
description of what to show, such as "a chart with these bars" or "a table with
these rows", and Lux draws it.

## Commands

You rarely need to type anything: ask the agent. These commands help when
something looks wrong:

| Command | What it does |
|---|---|
| `lux status` | Shows whether Lux is on for this project and the window is running |
| `lux doctor` | Checks the installation |
| `lux enable`, `lux disable` | Turns Lux on or off for this project |
| `lux display perf` | Shows how smoothly the window has been drawing |
| `lux terminal install` | Adds **New terminal** to the menu on this computer |

The [command and tool reference](docs/reference.md) lists every command and
everything an agent can ask Lux to do.

## Terminals

Run `lux terminal install` once on a computer. After that, **New terminal** in
the Clients menu opens a shell in its own Lux frame. Shells keep running if the
window restarts. The [user guide](docs/user-guide.md#terminals) has the
details.

## Using Lux From Your Own Program

Python programs can draw in Lux too. The
[Python Library Guide](docs/library.md) shows how.

## Privacy

Lux runs on your computer. Its background service accepts connections only
from your own machine, and the timing records it keeps stay on your machine.
The [user guide](docs/user-guide.md#logs-and-telemetry) describes its log file
and how to turn timing records off.

## How It Works

```text
Agent or program
  │ sends a description of what to show
  ▼
Lux background service
  │ keeps everything shown and handles clicks
  ▼
Lux window
  │ draws it
  ▼
Your screen
```

The background service holds everything that is on screen, so closing or
restarting the window loses nothing. The [user guide](docs/user-guide.md)
explains how sessions, menus, and services fit together.

## Acknowledgements

Lux draws with [Dear ImGui](https://github.com/ocornut/imgui) by Omar Cornut,
through the Python bindings in [imgui-bundle](https://github.com/pthom/imgui_bundle)
by Pascal Thomet. [FastMCP](https://github.com/jlowin/fastmcp) connects it to
agents.

## Documentation

[User Guide](docs/user-guide.md) |
[Command and Tool Reference](docs/reference.md) |
[Python Library Guide](docs/library.md) |
[Docs Guide](docs/README.md) |
[Target Architecture](docs/architecture/target/target.md) |
[Current Architecture](docs/architecture/system.tex) |
[Design Log](DESIGN.md) |
[PR/FAQ](prfaq.pdf) |
[Contributing](CONTRIBUTING.md) |
[Changelog](CHANGELOG.md)

## License

MIT
