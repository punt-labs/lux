# Terminal launchers

A launcher is a named program a Lux terminal can start. This document fixes the
mechanism for DES-103 decision 9 against the daemon, helper and Hub. The
decision record is DES-139 in `DESIGN.md`.

```toml
# ~/.punt-labs/lux/terminals.toml
# allow_runtime_launchers = true

[[launcher]]
name = "claude"
command = "claude"
cwd = "~/Coding"        # optional; default: home
hosts = ["pembroke"]    # optional; default: every host
```

## Who owns what

| Class | Process | Owns |
|---|---|---|
| `Launcher` | `luxd-pty` | One entry: validates its own table, says which hosts offer it, gives its argv and directory. `Launcher.SHELL` is the empty name. |
| `LauncherFile` | `luxd-pty` | The path, the change check, the permission check, the parse. Yields entries, problems and the runtime gate. |
| `LauncherCatalogue` | `luxd-pty` | The one list: file entries plus runtime entries. `resolve(name)`, `listing()`, `add`, `remove`, `refresh()`. Enforces the gate. |
| `SessionSpec` | `luxd-pty` | The resolved `Launcher` of one session, so a later edit never changes a running one. |
| `LauncherMenu` | helper | The menu entries: makes them equal to the catalogue's listing. Replaces `TerminalProjection`. |

`SessionCore.create` calls `resolve` before it admits a retry token, so a
refused name holds no token (DES-107). `roster.launch` still answers a repeated
token first.

## How the program runs

The daemon runs `$SHELL -l -i -c <command>`. An empty command runs `$SHELL -l`,
as today.

systemd and launchd give the daemon a PATH without `~/.local/bin` or Homebrew.
A login interactive shell reads the same startup files as a terminal opened by
hand, so a command that works at the prompt works in a launcher. DES-103 makes
`command` a full command line, which needs a shell anyway.

The daemon expands `~` in `cwd`. A missing directory is printed in the
terminal and the command does not run, with status 127. A program started in
the wrong directory can act on the wrong files.

## When the program is missing or exits at once

A launcher's session is **held** when its program exits with a non-zero status,
or within 5 seconds of starting. A held session keeps its frame and screen,
ends with `[process exited: status 127]`, and goes when the user closes the
frame (×, DES-109). Any other exit closes the frame, as `exit` does today. The
login shell is unchanged.

- The daemon decides once the child is reaped, because the status is unknown
  before that.
- A held session is not `finished`: it sends no CLOSE and no `ended` event, so
  `FinishDeadlines` never counts it and a restarted Display can attach to it.
- It takes no input, keeps its label, and counts toward the 16 sessions.
- `list` reports its state as `held`, and the helper keeps its window.

## A broken file or entry

| What is wrong | Effect |
|---|---|
| Not TOML, unreadable, wrong owner, world-writable | The last good list stays. Runtime registration is refused until the file reads. At daemon start the list is the shell alone. |
| One bad entry: unknown key, bad or duplicate name, wrong type | That entry is skipped. The others load. |
| File deleted | The list is empty and the gate is off. This is the user's choice, not a fault. |

Unknown keys are refused because a misspelled `command` would otherwise start a
shell. The names `New terminal` and empty are reserved.

The daemon logs each problem once per file version, with its line or entry
name. `lux terminal launcher ls` prints the file's path and the problems. The
Terminals menu gains `terminals.toml: 2 problems`; clicking it shows them in a
frame. No problem stops the daemon or an open terminal.

## Noticing a change

`LauncherCatalogue.refresh` runs from the daemon loop and calls `stat` at most
once a second. It compares mtime in nanoseconds, size, inode and mode, and
parses only on a difference. `new` and `launcher ls` check at once. Idle cost is
one `stat` a second, with no thread and no platform watcher.

On a change the daemon sends watchers `{"event": "launchers"}`. The helper then
sends `launcher_ls` and updates the menu. It does the same on every reconnect,
so a lost event cannot leave a stale menu.

## Permissions

The threat is another local user adding a command that the operator later
clicks. Lux already keeps `~/.punt-labs/lux` at mode 0700. The one remaining
route is a symlink to a file elsewhere, so the daemon checks the resolved file:
owned by the user or root, and not world-writable.

Group-writable is accepted. A umask of 0002 creates such files by default, and
refusing them would refuse the operator's own file. The file is no defence
against code already running as the user (DES-103).

## Routes that start a terminal

Only `luxd-pty` turns a name into a command. `LauncherCatalogue.resolve` is the
single place an unknown name is refused.

| Route | Carries | Unknown launcher |
|---|---|---|
| Menu `New terminal`, and `Mod+Return` | empty launcher | cannot be unknown |
| Menu launcher entry | the name | refused by the daemon; the helper shows the refusal in a frame |
| Relayed `terminal new` (no public route yet) | name, label, size, token | `not_found` |
| `lux terminal new` on CLI, MCP, REST, library (not built) | the same relayed request | `not_found` |
| Daemon socket `new` | `NewRequest` | `not_found` |
| Scene `terminal` element | a session id and `launcher` | starts nothing: `attach` only resumes (DES-106) |

No row carries a command line. `launcher add` is the one request that does, and
it starts nothing.

## Runtime registration

`add`, `ls` and `remove` are `terminal launcher` command classes on CLI, MCP,
REST and library (DES-087), relayed by the Hub to the helper (DES-107), which
passes them to the daemon. `LauncherCatalogue` checks
`allow_runtime_launchers`, so a client on the daemon's socket meets the same
gate.

- Refused with `rejected`, naming the key and the file.
- Held in memory only. `add` prints the `[[launcher]]` table to paste.
- A file entry wins over a runtime entry of the same name, and `add` of a file
  name is refused.
- `remove` of a file entry is refused: edit the file.
- Setting the key to false drops every runtime entry. Off takes effect.

## The menu

New terminal stays first and keeps `Mod+Return`. Launchers follow in label
order, the existing rule for commands. `SessionCallback` gains `leading`
(default false); a leading entry sorts before the rest.

A removed launcher must leave the menu, and the Hub has no way to remove one
callback. `callback unregister <id>` is added beside `callback register`, as a
store-locked lifecycle step. Dropping the listen leg instead would also drop the
terminal service and fail its pending calls.

The frame is `host :: Terminals :: claude`. A launcher chooses only the last
part: the session's default label is the launcher's name, then `claude (2)`.

## The picker

The host picker reads `service ls` for hosts and `terminal launcher ls --host`
for each host's launchers. It needs no second list.

## Before and after

| Case | Before | After |
|---|---|---|
| Menu | Terminals ▸ New terminal | Terminals ▸ New terminal (Mod+Return), claude, htop |
| Missing program | no way to ask for one | a frame `claude` stays, showing `command not found` and `status 127` |
| Broken file | no file is read | launchers stay as last read; `terminals.toml: 1 problem` opens the line and reason |
| Refused registration | no such command | `rejected: runtime launchers are off; set allow_runtime_launchers = true in ~/.punt-labs/lux/terminals.toml` |

## Slices

Each merges on its own. Slice 1 goes first; 2, 3 and 4 then run at once.
Paths: `pty/` is `src/punt_lux/pty/`; `stream/` and `ops/` are
`packages/punt-lux-client/src/punt_lux/wire/stream/` and `wire/operations/`.

| Slice | Write set | Starts from this failing test |
|---|---|---|
| 1. A program in the file appears and starts; early or failed exit is held | new `pty/launcher.py`, `launcher_file.py`, `launcher_catalogue.py`, `launcher_menu.py` (replaces `menu_projection.py`); `session_spec`, `core`, `live_sessions`, `session_labels`, `process_factory`, `holder`, `pty_spawn`, `program_exit`, `session`, `session_roster`, `control_dispatch`, `server`, `session_watch`, `terminal_keeper`, `menu_listener`, `sync_plan`, `listed_session`, `session_listing`; `stream/control.py`, new `stream/launcher_requests.py`; `model/session_callback.py`, `ops/callbacks.py`, `client/callback.py`, `rest/menus.py`, `hub/item_labels.py`; `docs/specs/terminal_lifecycle.tex`; `docs/architecture/terminal-lifecycle.md`, `system.tex` | A private daemon with one `[[launcher]]` added after start: `new` naming it runs the program. Today it is `not_found`. |
| 2. Removed entries leave the menu; problems and refused clicks are shown | `commands/callback_unregister.py` and its four doors; `hub/client_lifecycle.py`, `presence_writes.py`, `listener_slot.py`; `pty/launcher_menu.py`, `terminal_scenes.py` | An entry deleted from the file is gone from `menu_ls`. |
| 3. `launcher add`, `ls`, `remove` | new `commands/terminal_launcher_*.py`, `ops/launcher_requests.py`, `cli/terminal.py`, `tools/`, `rest/`, `client/`; `pty/relayed_request.py`, `terminal_requests.py`, `control_dispatch.py`, `launcher_catalogue.py`; `stream/launcher_requests.py`, `control.py` | `add` with the gate off is `rejected` at the daemon socket. |
| 4. Element `command` becomes `launcher` | `wire/model/elements/terminal.py`, `terminal_placement.py`; `stream/attach.py`, `control.py`; `display/terminal/`; `PROTOCOL_VERSION`; plugin skills | A scene with `launcher` round-trips; one with `command` is refused. |

Slice 1 also covers: every row of the broken-file table, the change throttle
with a fake clock, `hosts` filtering, and a program on PATH only through a shell
startup file.

## Versions and restarts

The Ghostty snapshot version does not change.

| Slice | Terminal wire | Hub to Display | Restart to take effect |
|---|---|---|---|
| 1 | 5 to 6 | unchanged | Hub, and the terminal daemon (ends open terminals) |
| 2 | unchanged | unchanged | Hub, and the terminal helper |
| 3 | 6 to 7 | unchanged | Hub, and the terminal daemon |
| 4 | +1 | 0.10 to 0.11 | Hub, Display and the terminal daemon |

A version bump makes `make restart` the install step, so a new helper never
talks to an old daemon. The helper is a child process the daemon respawns, so
restarting it alone keeps the shells. Installing several slices in one restart
ends open terminals once.

## Formal model

Slice 1 needs one. Holding a session changes the terminal lifecycle state
machine, so `terminal_lifecycle.tex` gains the `held` state: a held session
keeps its window, is never reaped by the finish deadline, and leaves on `kill`.
The fidelity variant is a reconcile that treats `held` as not running; it must
close a held window.

The rest needs none. The daemon reloads on its one thread, so nothing
interleaves. `callback unregister` is one more step under the existing store
lock.
