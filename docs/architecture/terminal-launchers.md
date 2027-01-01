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
A login interactive shell reads the user's startup files, so a program they put
on PATH is found. DES-103 makes `command` a full command line, which needs a
shell anyway.

A startup file that runs `exec bash`, `fish`, `zsh` or `tmux` replaces the shell
and drops the command, so the frame shows a shell. Guard that line so it is
skipped when a command was given:

```sh
[ -n "$BASH_EXECUTION_STRING" ] || exec fish
```

This is verified with bash. zsh and fish behaviour is unverified.

The daemon expands `~` in `cwd`. A missing directory is printed in the
terminal and the command does not run, with status 127. A program started in
the wrong directory can act on the wrong files.

## When the program fails

A launcher's session is **held** when its program exits with a non-zero status
(DES-157). A held session keeps its frame and screen, ends with
`[process exited: status 127]`, and goes when the user closes the frame (×,
DES-109). Any other exit closes the frame, however briefly the program ran.

Two cases are never held, unless the session's program never started:

- A session with an empty command. It is a shell, whatever its name.
- A program ended by Ctrl-C. The daemon reads the
  shell's status: killed by SIGINT (`tail -f`, which bash runs in its own
  place) or status 130 (a pipeline). A list such as `tail -f x; true` returns
  1 in bash after Ctrl-C, so it is held.

A session that never started is always held, with or without a command: its
directory cannot be entered, or its shell cannot be run. Nothing ran, and the
frame is the only place that says why. The child tells the daemon so itself,
because a shell that did start can also end with status 127.

A program can end while a child it started still holds the terminal. One
second after its status is known, the session ends by the same rule. Output
from that second is shown; later output of a background job is lost. A job the program left in
its own process group is ended: the group gets SIGHUP as soon as the program
exits, and SIGKILL 0.3 seconds later. A job in a group of its own, as an
interactive shell gives each job, survives.

The daemon decides only once it has the child's status, and signals nothing
before that: hanging up first would replace the status with SIGHUP. Today
`ProgramExit.notice` marks the session exited, and the sweep sends CLOSE, as
soon as the PTY closes. A program still alive 1 second after closing its
terminal is hung up as today, and held.

Between the PTY closing and the status arriving, at most 1 second, the session
still counts as live. `list` reports it as `running`, `attach` accepts a
Display, `kill` removes it, and there is no CLOSE and no `ended` event.
Otherwise reconcile would close the frame, or a Display would be refused and
never retry, before the daemon knows whether to hold it.

`held` is a new `SessionState`:

- It is not `finished`: no CLOSE, no `ended` event, so `FinishDeadlines` never
  counts it and a restarted Display can attach to it.
- It takes no input but still resizes, or tiling would clip the message.
  `SessionCore.resize` must accept it.
- It keeps its label and counts toward the 16 sessions.
- `list` reports it as `held`, and the helper keeps its window.
  `SessionListing`, which reconcile reads, must count `held` as live beside
  `running`.

## A broken file or entry

| What is wrong | Effect |
|---|---|
| Not TOML, unreadable, wrong owner, world-writable | The last good file entries stay. Runtime entries do not resolve, and `add` and `remove` are refused, until the file reads. At daemon start the list is the shell alone. |
| One bad entry: unknown key, bad or duplicate name, wrong type | That entry is skipped. The others load. |
| Over 16 KiB, or names too long to list together | As above; the file is refused as a file problem, without being read whole. |
| File deleted | The list is empty and the gate is off. This is the user's choice, not a fault. |

Unknown keys are refused because a misspelled `command` would otherwise start a
shell. The names `New terminal` and empty are reserved. A name is at most 59
characters, so that `name (16)` fits the 64-character label limit.

The daemon logs each problem once per file version, with its line or entry
name. `lux terminal launcher ls` prints the file's path and the problems. The
Terminals menu gains `terminals.toml: 2 problems`; clicking it shows them in a
frame. No problem stops the daemon or an open terminal.

## Noticing a change

`LauncherCatalogue.refresh` runs from the daemon loop and calls `stat` at most
once a second. It compares mtime in nanoseconds, size, inode, mode and owner,
and parses only on a difference. `new`, `ls`, `add` and `remove` check at once. Idle cost is
one `stat` a second, with no thread and no platform watcher.

On a change the daemon sends watchers `{"event": "launchers"}`. The helper then
sends `launcher_ls` and updates the menu. It does the same on every reconnect,
so a lost event cannot leave a stale menu.

## Permissions

The threat is another local user adding a command that the operator later
clicks. The Hub keeps `~/.punt-labs/lux` at mode 0700. `luxd-pty` does not check
that mode; at start it only refuses a socket under a directory that is
group-writable, world-writable or another user's. So the daemon checks the
resolved file itself: owned by the user or root, and not world-writable.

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
| Scene `terminal` element | a session id | starts nothing: `attach` only resumes (DES-106) |

No row carries a command line. `launcher add` is the one request that does, and
it starts nothing.

The element has no `command` field, since one could start nothing. A scene that
sends it is refused. The decoder ignores unknown keys, so it refuses this one by
name.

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

New terminal stays first and keeps `Mod+Return`. Its callback id stays
`terminal`; a launcher's is `launcher:<name>`, so none can replace it.
Launchers follow in label order, the existing rule for commands. `SessionCallback` gains `leading`
(default false); a leading entry sorts before the rest. Only the library and the
REST route can set it; the CLI and the MCP tool have no option for it.

A removed launcher must leave the menu, and the Hub has no way to remove one
callback. `callback unregister <id>` is added beside `callback register`, as a
store-locked lifecycle step. Dropping the listen leg instead would also drop the
terminal service and fail its pending calls.

It acts on the caller's own connection, and succeeds when there is no such
entry. A click routed before the removal is still delivered; the daemon then
refuses the name as `not_found` and starts nothing. It is on MCP, CLI, REST and
the library, with no slash command: the entry belongs to an applet with a
listen leg, which a one-shot command does not hold.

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

## Historical implementation slices

These slices record the original implementation plan. The launcher catalogue,
removal and refusal handling, terminal-element restriction and launcher
command adapters are implemented. The order below was 1, then 2 and 4, then 3,
because 3 and 4 both raised the terminal wire version.
Paths: `pty/` is `src/punt_lux/pty/`;
`stream/`, `model/` and `ops/` are `wire/stream/`, `wire/model/` and
`wire/operations/` in `packages/punt-lux-client/src/punt_lux/`.

| Slice | Planned write set | Original failing test |
|---|---|---|
| 1. A program in the file appears and starts; a failed exit is held | new `pty/launcher.py`, `launcher_file.py`, `launcher_catalogue.py`, `launcher_menu.py` (replaces `menu_projection.py`); `pty/` `session_spec`, `core`, `live_sessions`, `session_labels`, `session_state`, `session_lifecycle`, `session_watchers`, `process_factory`, `holder`, `pty_spawn`, `program_exit`, `session`, `session_roster`, `control_dispatch`, `server`, `session_watch`, `terminal_keeper`, `menu_listener`, `sync_plan`, `listed_session`, `session_listing`; `stream/control.py`, `session_events.py` (the `launchers` event fails `SessionEvent.from_dict`), new `launcher_requests.py`; for `leading`: `model/session_callback.py`, `menu_action.py`, `ops/callbacks.py`, `callback_fields.py`, `client/callback.py`, `_callback_ops.py`, `rest/menus.py`, `hub/member_entries.py`, `item_labels.py`; `docs/specs/terminal_lifecycle.tex`; `docs/architecture/terminal-lifecycle.md`, `system.tex` | A private daemon with one `[[launcher]]` added after start: `new` naming it runs the program. Today it is `not_found`. |
| 2. Removed entries leave the menu; problems and refused clicks are shown | `commands/callback_unregister.py` and its four doors; `hub/client_lifecycle.py`, `presence_writes.py`, `listener_slot.py`; `pty/launcher_menu.py`, `terminal_scenes.py` | An entry deleted from the file is gone from `menu_ls`. |
| 4. The element's `command` field is deleted | `model/elements/terminal.py`, `terminal_placement.py`; `stream/attach.py`, `control.py`; `display/terminal/`; `PROTOCOL_VERSION`; plugin skills | A scene that sends `command` is refused. |
| 3. `launcher add`, `ls`, `remove`, and `hosts` | new `commands/terminal_launcher_*.py`, `ops/launcher_requests.py`; `cli/terminal.py`, `tools/`, `rest/`, `client/`; `pty/launcher.py`, `launcher_catalogue.py`, `relayed_request.py`, `terminal_requests.py`, `control_dispatch.py`; `stream/launcher_requests.py`, `control.py` | `add` with the gate off is `rejected` at the daemon socket. |

Slice 1 also tests: each row of the broken-file table, the change throttle with a
fake clock, a program on PATH only through a startup file, Ctrl-C on `tail -f`
closing the frame, a shell that is never held, and a held
session that resizes. Until slice 3, an entry with `hosts` is skipped as an
unknown key.

## Versions and restarts

The Ghostty snapshot version does not change. All slices install at the end in
**one `make restart`**, which ends open terminals once.

| Slice | Terminal wire | Hub to Display | Must restart |
|---|---|---|---|
| 1 | 5 to 6 | unchanged | terminal daemon, Hub, Display |
| 2 | unchanged | unchanged | terminal daemon, Hub |
| 4 | 6 to 7 | 0.10 to 0.11 | terminal daemon, Hub, Display |
| 3 | 7 to 8 | unchanged | terminal daemon, Hub, Display |

The Display sends the terminal wire version in its hello, so it restarts on
every bump. `make reload` restarts only the Hub and leaves the old helper
running, so installing any slice alone also means `make restart`.

## Formal model

Slice 1 needs one. Holding a session changes the terminal lifecycle state
machine, so `terminal_lifecycle.tex` gains the `held` state: a held session
keeps its window, is never reaped by the finish deadline, and leaves on `kill`.
The fidelity variant is a reconcile that treats `held` as not running; it must
close a held window.

The rest needs none. The daemon reloads on its one thread, so nothing
interleaves. `callback unregister` is one more step under the existing store
lock.
