# lux

> Terminals, live graphics, and controls for your AI agents, in one window.

[![License](https://img.shields.io/github/license/punt-labs/lux)](LICENSE)
[![CI](https://img.shields.io/github/actions/workflow/status/punt-labs/lux/test.yml?label=CI)](https://github.com/punt-labs/lux/actions/workflows/test.yml)
[![PyPI](https://img.shields.io/pypi/v/punt-lux)](https://pypi.org/project/punt-lux/)
[![Python](https://img.shields.io/pypi/pyversions/punt-lux)](https://pypi.org/project/punt-lux/)
[![Working Backwards](https://img.shields.io/badge/Working%20Backwards-hypothesis-9E9E9E)](prfaq.pdf)

Lux puts your coding agents' terminals beside the charts, tables, and forms
they create. Several agents can share one desktop window, and each click
goes back to the program that drew the control. The picture shows Claude Code
charting a week of pull requests beside voice controls and a music player.

**Platforms:** macOS, Linux

**Stage:** alpha

![A Lux window with two terminals, a chart of pull requests made by an agent, a voice control panel, a music player, and the theme menu](docs/assets/overview.png)

## Quick Start

The published installer sets up **Claude Code**. For OpenCode, Pi, and Devin,
see [Choose Your Harness](#choose-your-harness) for availability.

```bash
curl -fsSL https://raw.githubusercontent.com/punt-labs/lux/2445fe36/install.sh | sh
```

Restart Claude Code. Ask it to “show a table in Lux with one row per changed
file and a column for the number of lines added.”

<details>
<summary>Manual Install</summary>

Download the same pinned installer:

```bash
curl -fsSL https://raw.githubusercontent.com/punt-labs/lux/2445fe36/install.sh -o install.sh
```

Read it before running it:

```bash
cat install.sh
```

Install or upgrade Lux:

```bash
sh install.sh
```

</details>

<details>
<summary>Verify the Installer and Installation</summary>

To check the downloaded file before running it, compare its checksum with
one you trust for the same revision:

```bash
shasum -a 256 install.sh
```

After installation, check the services and Claude Code plugin:

```bash
lux doctor
```

Check that the Display responds:

```bash
lux ping
```

</details>

## Features

- **Agent terminals** --- run Claude Code or any shell in a Lux terminal; shells keep running when the window restarts
- **Live graphics beside them** --- ask for a chart, a table, or a form and it appears next to the terminal, updating as the agent works
- **You can answer back** --- buttons, checkboxes, sliders, text fields, and table rows you select all reach the agent
- **Tables you can explore** --- search, filter, and open the details of a row without asking the agent again
- **Your repository, readable** --- browse a project's files in Lux, with formatted documents, links that work, pictures and a box that finds a file
- **Apps from other tools** --- voice controls, music players, and tutorials can share the window
- **Agents can read the screen** --- an agent can check exactly what Lux is showing, element by element, without a screenshot
- **A tidy desktop** --- each result opens in its own frame; frames can be moved, tiled, minimized to the bottom bar, and closed, and new ones do not take the keyboard while you type elsewhere
- **Display recovery** --- reopening the window restores scenes still held by the running Hub
- **Themes** --- Dark (the default) and Light, chosen from the menu; the whole screen and open terminals follow
- **Fonts** --- Lux > Fonts sets the typeface and size of the interface (Inter or the system sans) and of terminals (JetBrains Mono, Inconsolata or the system monospace), at once and across restarts

## What It Looks Like

*Claude Code running inside a Lux terminal.*

![Claude Code running in a Lux terminal frame](docs/assets/terminal.png)

*Other programs draw their own controls in Lux. vox, a text-to-speech tool, shows its voice settings and a music player. z-spec shows a tutorial with one lesson per tab.*

![Vox control panel with Notify, Voice and voice engine settings](docs/assets/vox-dark.png)

![Music player with play controls and a list of albums](docs/assets/music-player.png)

![Tutorial on Z notation with one tab per lesson](docs/assets/z-spec-tutorial.png)

Everything in these pictures is drawn by Lux. An agent or program sends Lux a
description of what to show, such as "a chart with these bars" or "a table with
these rows", and Lux draws it.

## Commands

Ask your agent to show you something: "show me the open pull requests as a
table I can filter", or "chart how long each test took, using Lux". The agent
decides how to lay it out, and you can ask for changes the same way. Programs
that add their own frames are in the Lux window's menus: vox's music player
under **Services**, a new terminal under **Services**, your computer,
**Terminals**.

| Command | What it does |
|---|---|
| `lux status` | Shows whether Lux is on for this project and the window is running |
| `lux doctor` | Checks the installation and Claude Code integration |
| `lux ping` | Checks whether the Display responds |
| `lux enable`, `lux disable` | Turns Lux on or off for this project |
| `lux terminal install` | Adds **New terminal** to the menu on this computer |
| `lux-files uninstall`, `lux-files install` | Turns the file browser off for good, or back on |

The [command and tool reference](docs/reference.md) lists every command and
everything an agent can ask Lux to do.

## Setup

**Optional: live test results.** Install the standalone `lux-test` applet on
the machine that runs the tests (from this workspace: `uv sync --extra display`;
outside the workspace, install a built `punt-lux-test` wheel). It is not part of
the core Lux install. Pytest is the first supported runner and must be on PATH.
From a Lux terminal, run `lux-test -- tests/` to see live results in the same
Room. If the terminal belongs to a connected remote Hub, the tests and reruns
run on that machine. Click **Rerun** beside a failed test, **Rerun Failed**, or
**Rerun All**. Each terminal gets its own results frame unless you override the
ID with `--frame-id`. Targeted reruns replace the original test paths with the
displayed pytest node IDs and keep pytest options. For plugin options that take
a value, use the single-token form (for example, `--cov=src`). **Rerun All**
repeats the original arguments. Press Ctrl+C in the terminal to stop accepting
reruns, or add `--once` before `--` to exit with pytest's status after one run.

### Choose Your Harness

You can run any shell in a Lux terminal. The integration available to an
agent depends on its harness and which Lux installer you have.

| Harness | Integration | Availability |
| --- | --- | --- |
| Claude Code | Marketplace plugin with `/lux:` commands, skills, and interactive scenes | Published [Quick Start](#quick-start) |
| OpenCode | `/lux/` commands, skills, a sidebar, and optional automatic turns | Tested locally on Linux with the multi-host installer |
| Pi | `/lux:` commands, conversation-owned scenes and topics, optional automatic wake | [Pi setup](plugins/pi/README.md) for builds with the native extension, tested with Pi 1.12.0 |
| Devin | Local plugin with Lux tools and CLI guidance | Requires the multi-host installer and `devin auth login`; signed-in use remains unverified |

### Select Local Hosts

Use `install.sh` for installation and upgrades. The multi-host installer is
unreleased. The Quick Start script above requires Claude Code and does not
accept `--plugins`. If you have the multi-host script and matching build,
preview the selection first:

```bash
sh install.sh --dry-run
```

For example, to select only OpenCode:

```bash
sh install.sh --plugins opencode
```

If this machine connects to a Display over SSH, establish the forward first.
On the remote machine, include `--no-display` on each install and upgrade.
This updates the Hub and plugins while leaving the forwarded socket alone.

```bash
sh install.sh --plugins opencode --no-display
```

Use a comma-separated list such as `--plugins opencode,pi` for multiple hosts.
Omit `--plugins` to detect the host CLIs on PATH. `LUX_PLUGINS` supplies a
default selection. `--plugins none` or `--no-plugin` installs the CLI and Hub
without host plugins or Display setup. Upgrades can restart the Hub and Display.
The selection names are `claude`, `opencode`, `pi`, and `devin`. Restart each
selected host after installation. Enable a project separately with `lux enable`.
See [OpenCode diagnostics](docs/opencode-doctor.md) for health checks and recovery.

On macOS and Linux (Intel/AMD 64-bit or ARM64), the installer for a Lux release
that ships `lux-trust` installs the matching executable beside `lux`. It checks
the release checksum before replacing an existing copy. No Go installation is
needed, and installing the executable does not enroll or trust a machine.
Lux v0.41.0 did not ship `lux-trust` and leaves any existing copy unchanged.

The installer keeps receipts in `~/.local/share/punt-labs/lux/registrations`
and refuses conflicting manual registrations. It rolls back earlier plugin
changes if a later manager fails. CLI and service updates are separate.
`lux uninstall` removes managed registrations and retains cached versions.
An older user-level `lux@punt-labs` installation can update through Claude
when its marketplace offers the matching release. Without a Lux receipt it
remains user-owned: use `claude plugin uninstall lux@punt-labs --scope user`
to remove it. Claude updates run last because its marketplace cannot restore
an arbitrary prior version. If verification fails, check `claude plugin list`.
Set `LUX_NO_PLUGIN=1` to skip plugins or `0` for normal selection. Other
values fail before setup.
These receipts and their lock belong to the user across all checkouts,
including installations outside Git. If a host manager is unavailable, automatic removal keeps its
receipt for a later retry. The OpenCode link can be removed without its CLI.

### Claude Code

A click, a submitted form or any other input can wake an idle session, so you
need not ask the agent to look. Wake is off until you start Claude Code with the
Lux channel:

```bash
claude --dangerously-load-development-channels plugin:lux@punt-labs
```

Claude Code asks you to confirm this at each start. If your organization has
approved the Lux plugin as a channel, use `--channels plugin:lux@punt-labs`
instead, with no question.

Wake also needs [`mcp-proxy`](https://github.com/punt-labs/mcp-proxy) 0.7.0 or
later on your PATH. Installing Lux for Claude Code adds it, with Homebrew if you
have it and otherwise as a checked download in `~/.local/bin`. One you already
have is never changed, and removing Lux leaves it in place. If it cannot be added,
the installer says that wake is off and how to fix it; everything else in Lux
works. If a click does nothing, run `lux doctor`. If the Hub was not running when
Claude Code started, run `/mcp` and reconnect `lux` and `lux-notices`. Input
waiting when the Hub restarts is lost.

### OpenCode

The [native OpenCode plugin](plugins/opencode/README.md) gives each
conversation its own Lux connection, including when two conversations run in
the same directory. A manually configured shared HTTP connection can mix up forms and
clicks between conversations.

Use `/lux` or `/lux/status` to check activation, `/lux/enable` and
`/lux/disable` to change it, and `/lux/ping` to check the Display. The
plugin leaves Claude Code permissions and guides untouched. Set `LUX_OPENCODE_URL` in
the OpenCode server environment for a different loopback Hub endpoint.

Type `/lux/` for command and skill completion. OpenCode uses
`/lux/scene-show` where Claude Code uses `/lux:scene-show`. Both hosts
share the same 28 command definitions and 14 skills. In OpenCode, native
operations run immediately and skills such as `/lux/scene-form` ask the
model to build the scene. The plugin includes the skills.

`/lux/connect` keeps the project connected for this terminal profile until
`/lux/disconnect`. Use `/lux/topic-recv` to read input manually. To let new
input start a model turn in this conversation, use `/lux/wake-on`. Model
charges can apply. `/lux/wake-off` stops automatic turns. Lux remembers both
choices across reloads and restarts.

## Terminals

Run `lux terminal install` once on a computer. After that, **New terminal** in
Services, your computer, Terminals opens a shell in its own Lux frame. Shells keep running if the
window restarts. The [user guide](docs/user-guide.md#terminals) has the
details.

To put a program under **Services → your computer → Development**, add
`folder = "Development"` to its `[[launcher]]` in `~/.punt-labs/lux/terminals.toml`.
Programs without a folder stay under **Terminals**.

For **Projects → lux → Git**, use `project = "~/Coding/punt-labs/lux"` on
a launcher named `Git`. The project path also sets the working directory,
so omit `cwd` and `folder`. You can reuse `Git` in another project or folder.

The Display sends terminal input and resize events and receives terminal output
and snapshots over a second connection that the terminal's own Hub opens to the
Display. The Display never connects directly to the terminal daemon. That Hub
forwards the stream to its machine's `luxd-pty` daemon, which owns the shell
processes. Pair an SSH-accessible Hub with `lux-trust accept --ssh` for a
[direct connection](docs/guide-remote-display.md#pair-a-hub-you-can-already-reach-over-ssh),
or add `--install` if Lux is not installed on the remote host.
See the [remote display guide](docs/guide-remote-display.md) for other setups.
If the Hub restarts, the terminal shows as disconnected and
drops keystrokes until it reconnects to the same shell and recovers its history.
A restart alone pauses nothing and lifts no pause.
If you typed while it was away, every terminal pauses, so the rest of a
half-sent command cannot run. When the window itself starts, each terminal that
was already running is paused too; new terminals are not. Press
Ctrl+Shift+Space in a paused terminal to resume that one.
With several Hubs, a lost Hub's terminal keeps its space and the keyboard, so
losing a Hub never moves typing to another machine.

## Files

Choose **Services**, your computer, **Files** and a project to read it in Lux.
It lists the repositories where Lux is turned on, and it needs no agent. If one
is missing, run `lux enable` in it once.

To read anything else on this computer, ask an agent to open it, or run
`lux-files open <path>` with a file or a folder. The
[user guide](docs/user-guide.md#browsing-a-repository) has the details.

## Lux on a Mac

Lux is an app in the `Applications` folder of your home folder. You can keep it
in the Dock or open it from Spotlight. Lux puts it there and keeps it up to date.
If the app goes missing, `lux display restart` puts it back;
`lux display uninstall` removes it.

## Keyboard Shortcuts

Press Ctrl+Shift+K (Cmd+K on macOS) or choose **Help ▸ Keys** to see every
shortcut in a floating Keys panel. Every shortcut can be changed in
`~/.punt-labs/lux/keymap.toml`, and the panel shows the ones in force:

```toml
[keys]
new-terminal = "Mod+Y"
```

Restart the Display after editing it. The
[user guide](docs/user-guide.md#changing-the-keyboard-shortcuts) lists the
actions and the rules.

## How It Works

```text
 Machine A                          Machine B
 agents, programs, terminals        agents, programs, terminals
   │ describe what to show            │
   ▼                                  ▼
 Lux background service             Lux background service
   │ keeps it and handles clicks      │
   └──────────────┬───────────────────┘
                  ▼
             Lux window
                  │ draws everything from every machine
                  ▼
             Your screen
```

Each machine runs its own background service, which holds everything its
agents and programs have shown and runs their click handlers. One window
shows them all, and a click goes back to the machine that drew what you
clicked. The terminal service keeps shells running independently of the
window. Lux trusts programs on your machines and is designed for one user. The
[user guide](docs/user-guide.md) explains how sessions, menus, and services
fit together.

The background service listens on your own machine only, and it answers a
request only when the address it was sent to is a loopback name (`127.0.0.1`,
`localhost` or `[::1]`), and it refuses any request that carries a browser
`Origin` other than a loopback one. A web page on another site can therefore
neither change anything in Lux nor read its answers, nor open its `/ws`
connection. This protects against a web page tricking your browser into
talking to Lux (DNS rebinding and cross-site requests). It does not
protect against other programs running on your machine, which are trusted
([DES-055](DESIGN.md), [DES-087](DESIGN.md)).

## How Lux Compares

[herdr](https://github.com/ogulcancelik/herdr) runs coding agents in the panes
of a terminal multiplexer, shows which agents are working or waiting for you,
and works from any terminal, including over SSH. Lux also runs agents in
terminals and adds graphics, controls, and other programs' apps beside them.
Lux needs a graphical desktop, and it does not yet show whether each agent is
working or waiting.

[Claude artifacts](https://code.claude.com/docs/en/artifacts),
[MCP Apps](https://blog.modelcontextprotocol.io/posts/2026-01-26-mcp-apps/),
and [Gemini Canvas](https://gemini.google.com/canvas) let an agent build a web
page that you can share and comment on. What Lux shows stays on machines you
own and cannot be shared with other people yet. In Lux, agents send a description of what to show
rather than page code, so they can read back what is on screen and change one
part of it, and several agents and programs share one window that they keep up
to date.

## Acknowledgements

Lux draws with [Dear ImGui](https://github.com/ocornut/imgui) by Omar Cornut,
through the Python bindings in [imgui-bundle](https://github.com/pthom/imgui_bundle)
by Pascal Thomet. [FastMCP](https://github.com/jlowin/fastmcp) connects it to
agents.

## Documentation

[User Guide](docs/user-guide.md) |
[OpenCode](plugins/opencode/README.md) |
[OpenCode Diagnostics](docs/opencode-doctor.md) |
[Command and Tool Reference](docs/reference.md) |
[Design System](docs/design-system.md) |
[Python Library Guide](docs/library.md) |
[Docs Guide](docs/README.md) |
[Target Architecture](docs/architecture/target/target.md) |
[Current Architecture](docs/architecture/system.pdf) |
[Design Log](DESIGN.md) |
[PR/FAQ](prfaq.pdf) |
[Privacy](PRIVACY.md) |
[Contributing](CONTRIBUTING.md) |
[Changelog](CHANGELOG.md)

## License

MIT
