# lux

> Terminals, live graphics, and controls for your AI agents, in one window.

[![License](https://img.shields.io/github/license/punt-labs/lux)](LICENSE)
[![CI](https://img.shields.io/github/actions/workflow/status/punt-labs/lux/test.yml?label=CI)](https://github.com/punt-labs/lux/actions/workflows/test.yml)
[![PyPI](https://img.shields.io/pypi/v/punt-lux)](https://pypi.org/project/punt-lux/)
[![Python](https://img.shields.io/pypi/pyversions/punt-lux)](https://pypi.org/project/punt-lux/)
[![Working Backwards](https://img.shields.io/badge/Working%20Backwards-hypothesis-9E9E9E)](prfaq.pdf)

Lux is one window on your desktop where coding agents run and show their work.
Agents such as Claude Code run in Lux terminals. Next to them, agents and other
programs draw charts, tables, forms, and control panels that stay live: they
update while you watch, and your clicks go back to whoever drew them. In the
picture below, one Claude Code session has charted a week of pull requests,
and vox, a text-to-speech tool, has added its voice controls and music player.

Lux is multi-host and multi-agent by design. The background service that holds
what is shown, the window that draws it, and the service that runs the
terminals are separate processes that talk over a protocol. One window shows
agents and programs running on several of your machines at once, and any
number of them can draw in it. Lux is not multi-user yet: it is one person's
window.

**Platforms:** macOS, Linux

**Stage:** alpha

![A Lux window with two terminals, a chart of pull requests made by an agent, a voice control panel, a music player, and the theme menu](docs/assets/overview.png)

## Quick Start

```bash
curl -fsSL https://raw.githubusercontent.com/punt-labs/lux/423bdf3d/install.sh | sh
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
curl -fsSL https://raw.githubusercontent.com/punt-labs/lux/423bdf3d/install.sh -o install.sh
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

- **Agent terminals** --- run Claude Code or any shell in a Lux terminal; shells keep running when the window restarts
- **Live graphics beside them** --- ask for a chart, a table, or a form and it appears next to the terminal, updating as the agent works
- **You can answer back** --- buttons, checkboxes, sliders, text fields, and table rows you select all reach the agent
- **Tables you can explore** --- search, filter, and open the details of a row without asking the agent again
- **Apps from other tools** --- vox's voice controls and music player and z-spec's tutorials run in the same window
- **Agents can read the screen** --- an agent can check exactly what Lux is showing, element by element, without a screenshot
- **A tidy desktop** --- each result opens in its own frame; frames can be tabbed, docked, and closed, and new ones never steal focus
- **Nothing lost on restart** --- if the window closes or crashes, everything comes back when it reopens
- **Themes** --- 17 color themes, chosen from the menu

## What It Looks Like

*Claude Code running inside a Lux terminal.*

![Claude Code running in a Lux terminal frame](docs/assets/terminal.png)

*Other programs draw their own controls in Lux. vox, a text-to-speech tool, shows its voice settings and a music player. z-spec shows a tutorial with one lesson per tab.*

![Voice control panel with notification, mic, and voice settings](docs/assets/vox-panel.png)

![Music player with play controls and a list of albums](docs/assets/music-player.png)

![Tutorial on Z notation with one tab per lesson](docs/assets/z-spec-tutorial.png)

Everything in these pictures is drawn by Lux. An agent or program sends Lux a
description of what to show, such as "a chart with these bars" or "a table with
these rows", and Lux draws it.

## Using Lux

Ask your agent to show you something: "show me the open pull requests as a
table I can filter", or "chart how long each test took, using Lux". The agent
decides how to lay it out, and you can ask for changes the same way. Programs
that add their own frames are in the Lux window's menus: vox's music player
under **Services**, a new terminal under **Services**, your computer,
**Terminals**.

### Select local hosts

The multi-host installer requires a Lux wheel built with plugin bundles.
The pinned Quick Start above installs the published Claude Code release.
Check `lux install --help` for `--plugins` before using these commands.

```bash
lux install --dry-run
lux install --plugins opencode,pi
lux install --plugins claude,devin --non-interactive
lux uninstall --plugins pi
```

Omit `--plugins` to detect the host CLIs on PATH. Use `--plugins none` or
`--no-plugin` for CLI only. `LUX_PLUGINS` supplies a default selection.
Devin needs `devin auth login` and uses local scope. Pi installs a Lux CLI
skill. Claude uses the Punt Labs marketplace. OpenCode loads a versioned
server and terminal plugin from its user plugin directory. Restart each
selected host after installation. Enable a checkout separately with `lux enable`.
See [OpenCode diagnostics](docs/opencode-doctor.md) for health checks and recovery.

The installer keeps receipts in `~/.local/share/punt-labs/lux/registrations`
and refuses conflicting manual registrations. It rolls back earlier plugin
changes if a later manager fails. CLI and service updates are separate.
`lux uninstall` removes managed registrations and retains cached versions.
An older user-level `lux@punt-labs` installation can update through Claude
when its marketplace offers the matching release. Without a Lux receipt it
remains user-owned: use `claude plugin uninstall lux@punt-labs --scope user`
to remove it. Claude updates run last because its marketplace cannot restore
an arbitrary prior version. If verification fails, check `claude plugin list`.
Lux 0.38.0 also accepts the Claude marketplace plugin at 0.37.0. Both use
the same HTTP MCP tools and checkout settings. Set `LUX_NO_PLUGIN=1` for
CLI-only setup, or `0` for normal selection. Other values fail before setup.
These receipts and their lock belong to the user across all checkouts,
including installations outside Git. Ethos stores repository audit data
separately. If a host manager is unavailable, automatic removal keeps its
receipt for a later retry. The OpenCode link can be removed without its CLI.

To build from a checkout, run `uv sync --locked`, then
`uv run python tools/opencode_release.py` and `uv build --wheel --package punt-lux`.
The builder reads the version from `pyproject.toml` and uses npm
to install locked production dependencies with lifecycle scripts disabled.

### OpenCode

The [native OpenCode plugin](plugins/opencode/README.md) gives each
conversation its own Lux connection, including when two conversations run in
the same directory. Install it from this checkout alongside a matching Lux
Hub. A manually configured shared HTTP connection can mix up forms and
clicks between conversations.

Use `/lux` or `/lux/status` to check activation, `/lux/enable` and
`/lux/disable` to change it, and `/lux/ping` to check the Display. The
plugin sends `integration: "opencode"` to the `enablement` tool to leave
Claude Code permissions and guides untouched. Set `LUX_OPENCODE_URL` in
the OpenCode server environment for a different loopback Hub endpoint.

Type `/lux/` for command and skill completion. OpenCode uses
`/lux/scene-show` where Claude Code uses `/lux:scene-show`. Both hosts
share the same 28 command definitions and 12 skills. In OpenCode, native
operations run immediately and skills such as `/lux/scene-form` ask the
model to build the scene. The plugin includes the skills.

## Commands

You rarely need to type anything. These commands help when something looks
wrong:

| Command | What it does |
|---|---|
| `lux status` | Shows whether Lux is on for this project and the window is running |
| `lux doctor` | Checks the installation |
| `lux enable`, `lux disable` | Turns Lux on or off for this project |
| `lux terminal install` | Adds **New terminal** to the menu on this computer |

The [command and tool reference](docs/reference.md) lists every command and
everything an agent can ask Lux to do.

## Terminals

Run `lux terminal install` once on a computer. After that, **New terminal** in
Services, your computer, Terminals opens a shell in its own Lux frame. Shells keep running if the
window restarts. The [user guide](docs/user-guide.md#terminals) has the
details.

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

## Using Lux From Your Own Program

Python programs can draw in Lux too. The
[Python Library Guide](docs/library.md) shows how.

### Listen for app events

`LuxHubClient.connect` builds a listener for the local Hub. An app can change
its subscriptions while the Hub is down. Run `listen()` to connect and keep
reconnecting. For example, these are the handlers and controls for a build
monitor:

```python
from punt_lux.client.hub_client import LuxHubClient
from punt_lux.wire.model.client_identity import ClientIdentity

listener = LuxHubClient.connect(
    ClientIdentity(kind="app", name="build-monitor"),
    on_callback=lambda key: print("Menu click:", key),
    on_event=lambda topic, payload: print(topic, payload),
)


def set_build_notifications(enabled: bool) -> None:
    if enabled:
        listener.subscribe("build.finished")
    else:
        listener.unsubscribe("build.finished")


def status() -> None:
    print("Live connection:", listener.connection_id or "offline")
    print("Requested topics:", sorted(listener.desired_topics))
```

Call `set_build_notifications` when the user changes the setting. Start
`await listener.listen()` in your app's async entry point. The listener
restores the saved choices automatically. Calling `subscribe` unconditionally
at startup would override a saved opt-out.

- `connection_id` is empty while disconnected. `desired_topics` reports what
  the app requested, including offline changes. It does not confirm delivery.
- `unsubscribe` also silences queued events and topics another caller registered
  under the same identity. `subscribe` restores delivery. `stop()` ends retries
  after the current socket closes and leaves these choices intact.
- Local `kind="app"` listeners use a private SQLite database under
  `~/.punt-labs/lux/` per identity. Keep the same app name, host and repository
  to recover choices after restart. Session listeners and clients constructed
  with a fixed WebSocket URL keep choices in memory only.
- If saving fails, changes take effect in the running app. Lux logs a warning
  and retries automatically, doubling the delay from 0.1 seconds up to 5 seconds.
  A restart before the save succeeds may restore the earlier choice. If warnings
  persist, check free space and write access to the Lux directory.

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
clicked. Closing or restarting the window loses nothing. The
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

## Where Lux Is Going

Lux, [vox](https://github.com/punt-labs/vox) (voice), and
[biff](https://github.com/punt-labs/biff) (messaging between agents and people)
are being integrated into one workspace for a team of agents. Agents will
collaborate through shared, structured boards in Lux and messages in biff, and
bring their questions to you by voice or on screen, across all of your
machines. The [PR/FAQ](prfaq.pdf) describes that direction.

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
[Current Architecture](docs/architecture/system.pdf) |
[Design Log](DESIGN.md) |
[PR/FAQ](prfaq.pdf) |
[Privacy](PRIVACY.md) |
[Contributing](CONTRIBUTING.md) |
[Changelog](CHANGELOG.md)

## License

MIT
