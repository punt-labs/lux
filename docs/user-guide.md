# Lux User Guide

This guide covers details that the [README](../README.md) summarizes: how a
Claude Code session connects to Lux, how session menu entries work, which
permission rules `lux enable` writes, where Lux writes logs and telemetry, how
service restarts decide that a new process is ready, and how terminals run.

## How a Session Connects

The Lux plugin connects Claude Code directly to `luxd`, the Hub service, at
its MCP endpoint. No extra process runs per session in that path:

```json
{
  "mcpServers": {
    "lux": { "type": "http", "url": "http://127.0.0.1:8430/mcp" }
  }
}
```

`luxd` listens only on loopback (`127.0.0.1`), so only programs on the same
machine can reach it. The Hub sends scenes to the Lux window, and the window
sends clicks and value changes back to the Hub. Restarting the window does not
lose scenes, because the Hub holds them.

To configure a session by hand and check the connection, see
[Connecting to `luxd`'s MCP endpoint directly](library.md#connecting-to-luxds-mcp-endpoint-directly).

## Session Menus and Applets

The menu bar has one submenu per Claude Code session. A session's own MCP
connection cannot receive menu clicks, so menu entries belong to **applets**:
small programs that keep a persistent connection to `luxd` and handle clicks
on their entries.

`lux-beads` is the applet that ships with Lux. The plugin's session-start hook
starts one for each session, in that session's repository. It:

- registers the session's "Beads" menu entry
- loads the repository's issue board when the entry is registered, and shows
  that board immediately when the entry is clicked
- reloads the board after each click and replaces it in place, without taking
  focus
- keeps showing the last board if a reload fails, and writes the reason to its
  log
- shows "Loading issues…" only if no board has loaded yet
- checks every few seconds whether its session's process still exists, and
  exits when it does not

`luxd` refuses `callback_register` from a connection that has no persistent
listener, because that connection could never receive the click. This is why
the MCP tools a session uses cannot own menu entries. An agent can still add
its own menus with `menu_set`; those items raise one of the agent's frames or
send a `lux.menu` event that the agent reads with `topic_recv`.

## Repository Integration

Run `lux enable` in a git checkout to turn Lux on for yourself. It writes an
ignored marker and guide under `.punt-labs/local/lux/` and imports the guide in
`CLAUDE.local.md`. The repository must have the Punt Labs gitignore baseline
covering these directories, `CLAUDE.local.md`, `.claude/settings.local.json`
and sibling `.*.punt-import.lock` files.

Use `lux enable --scope project` to enable Lux for everyone and commit the
marker, guide, import, and settings in a reviewed change. Use
`lux enable --refresh` (and the appropriate scope) to update a pinned guide;
starting a session or upgrading Lux never rewrites it.

Personal `lux disable` turns off Lux in your checkout, even when it is
enabled for the project. It cannot unload the shared guide or withdraw shared
permissions. Use `lux disable --scope project --opt-out` to record a repo-wide
opt-out, and `lux enable --scope project --clear-opt-out` to undo it. Use
`lux status` or `lux doctor` to see which file decides the current state.

When integration is off, Lux hooks do not run applets and repo-bound MCP tools
are dormant apart from status and enablement. The personal display preference
is independent: `/lux y` and `/lux n` write
`.punt-labs/local/lux/display.local.md` in the main checkout (or in the
invoking worktree if the main repository is bare). Lux reads the
old `.punt-labs/lux.md` preference if no local preference exists; enabling
copies the old value without changing the legacy file.

## Permission Rules

`lux enable` adds these rules to the checkout's `.claude/settings.local.json`,
or to `.claude/settings.json` with `--scope project`. `lux disable` removes
only the Lux entries in the matching scope.

Allowed without a prompt:

- `Bash(lux:*)`
- `mcp__plugin_lux_lux__*`
- `Skill(lux:*)`

Claude Code asks before running:

- `lux install`, `uninstall`, `enable`, `disable`, and `hook`
- `lux hub install`, `uninstall`, `start`, `stop`, `restart`, and `doctor`
- `lux display install`, `uninstall`, `start`, `stop`, `restart`, `doctor`,
  and `serve`

Each command is written as a `Bash(<command>:*)` rule, for example
`Bash(lux hub restart:*)`. A command that starts with an option, such as
`lux --version`, does not prompt. Both commands also remove `Bash(lux -*)`,
which earlier versions added.

## Logs and Telemetry

Lux writes diagnostics to the private rotating file
`~/.punt-labs/lux/logs/lux.log`. Set `LUX_LOG_LEVEL=DEBUG` for more detail.
The Hub records allowlisted operation durations and outcomes, and the Display
records first-paint durations without scene identifiers, separately in
`~/.punt-labs/lux/telemetry.db`, with 90-day retention and no network export
by default. Set `LUX_TELEMETRY=off` or `PUNT_TELEMETRY=off` in the daemons'
environments to disable capture.

`lux display perf` reports how smoothly the window painted over the last 60
seconds: the number of frames, the 50th, 95th and 99th percentile and maximum
time between frames, the count of slow frames, the share of active time at or
under 20 ms per frame, the share of the minute the window was idle, and the
frames painted in each second. `--json` prints the same report as one JSON
object.

## Service Restarts

`lux display restart` requires the new process and its owned socket, plus a
successful Hub `GET /display` reply naming that same PID and its pinned
`hub_connection_id`. It then requires matching replies on that same Hub dial
and a live owned socket for three seconds, within the
30-second readiness deadline. A crash during this window fails
instead of accepting a replacement from a crash loop. The Hub must be reachable:
start it first (`make restart` already does). A replacement Hub dial or a pending probe restarts the stability
window; an inconclusive slow reply alone does not prove a crash. Hub restart
readiness is unchanged.

Local ownership probes make one connection within the remaining deadline.
Hub probes share one budget across connection, headers, and body reads.
The first reply starts a dial's stability window; later replies credit time only
up to their request's send time, excluding response delivery and local-check time.

Display readiness errors explain the missing connection or observed exit and,
when available, include the last 12 lines (at most 4096 bytes) of
`~/.punt-labs/lux/logs/luxd-display-stderr.log`, which can explain window startup
failures such as an unavailable monitor while the screen is locked.
This tail is best-effort and includes the file's modification time. Only stderr
modified since the restart began is attached; older output is explicitly omitted.
Generated launchd plists omit `StandardErrorPath`; this tail is available only
with separately configured stderr redirection. Without a capture file the tail
is omitted.
Transport failures reset the stability window and remain pending until the deadline;
timeout diagnostics include the last transport error.

Restart readiness failures are recorded in `~/.punt-labs/lux/logs/lux.log`
before the CLI reports failure. On macOS, the entry includes the service label
and the exit status of a read-only `launchctl print gui/<uid>/<label>` probe,
bounded to two seconds. A failed install bootstrap logs the label and plist path and
leaves the requested configuration on disk. It does not automatically restore
or boot out another job: bootstrap failure does not prove the replacement is
unregistered. Inspect `launchctl print gui/$(id -u)/<label>` before choosing
the appropriate service `start` or `install` command to retry.

If restart's kickstart reports that the launchd service is missing (rc=113),
Lux logs a warning and bootstraps the installed plist, then waits for the
normal process and readiness witnesses. This recovery applies to both Hub
and Display. A missing plist or any other kickstart failure still fails;
restart never boots out another registration as a fallback.

Every successful launchd bootout logs its service target at INFO, including
explicit stop, uninstall, and changed-plist upgrades. Stop retains the plist
but unloads the launchd registration.

## Terminals

Terminals are run by `luxd-pty`, a per-machine service that owns the shells.
You choose which machines run it; no Display or terminal element starts it on
a machine by itself. Install it with the `terminal` extra, then:

```bash
lux terminal install
```

`lux terminal status` reads the service state without starting anything.
`lux terminal uninstall` stops the shells it holds and removes the service
registration. `lux terminal restart` restarts the service and ends its shells.

The running service registers **New terminal** under its entry in the
Clients menu. Each click starts one more shell in its own window, titled
`Terminal N` with the lowest number no running terminal holds. A window closes
when its shell exits. Registering the entry starts no shell.

The service binds `~/.punt-labs/lux/pty/luxd-pty.sock` in a private directory.
Clients must have the same OS user and negotiate matching wire and snapshot
versions. Sessions survive client disconnects; stopping the service ends them.
If the service is not running, the Display reports that this machine needs
it enabled and never starts it. Set `LUX_PTY_SOCKET` on the Display to use a
different socket. Closing the Display releases its views and connection, not
the service or its shells.

Several viewers may attach to the same session. Output is credit-controlled
per viewer: a stalled viewer receives a fresh snapshot instead of an unbounded
backlog. The last viewer to type or request a resize sets the grid size.

For an isolated foreground instance with its own socket, run:

```bash
uv run --extra terminal luxd-pty --socket /tmp/private-lux-pty/p.sock
```
