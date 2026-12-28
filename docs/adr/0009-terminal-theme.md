# ADR-0009: Programs in a terminal are told which theme it wears

- **Status:** SHIPPED. The tmux refresh (section 7) is the operator's decision
  of 2026-12-25.
- **Date:** 2026-12-25
- **Builds on:** DES-106 (sessions), DES-138 (terminals are part of the theme),
  DES-139 (launchers), DES-140 (Light and Dark), DES-141 (the Display saves the
  choice), [ADR-0007](0007-independent-terminal-owner-and-replicas.md) (only the
  daemon's parser answers programs).
- **Evidence:** the runs under [Evidence](#evidence).

## Context

The Display paints its terminal replicas in the theme's colours (DES-138).
`luxd-pty` owns the parser that answers programs, and it does not know the
theme. It answers nothing to the foreground, background and colour-scheme
queries, and answers palette queries with Ghostty's own palette. A program that
follows its terminal therefore cannot follow Lux.

Ghostty reports that it knows mode 2031, the request to be told when the colour
scheme changes, but it never sends the notice. The daemon has to.

## Decision

### What a user sees

| Moment | With this decision |
| --- | --- |
| A program starts | A program that asks its terminal for colours gets those of Light or Dark |
| Light or Dark is chosen while it runs | A program that set mode 2031 is told and can redraw; OpenCode does. One that only asked at start keeps what it drew until restarted; the default and 16 named colours repaint anyway |
| The Display restarts | Sessions repaint; no notice unless the theme differs |
| The terminal daemon restarts | Sessions end. A terminal opened before the Display has redialled (about a second with a terminal open, up to 30 with none), or with no Display, starts Dark. When the Display declares, it takes that theme and programs that set mode 2031 are told |
| No Display attached | The session keeps its last theme |
| Inside tmux | Right at attach. After a change, a program that asks afterwards gets the new colours (section 7). Programs already running are not told |

A program locked to one theme keeps it. There is nothing to configure.

### 1. One table of terminal colours, used by both processes

`TerminalColours` and its Dark and Light values live in `punt_lux.terminal`,
which the Display and the daemon both import. `LuxTheme` composes it. The wire
carries the theme's name, not its colours. The daemon needs the table itself,
because a session made before any Display has spoken is Dark.

### 2. The daemon answers from the session's theme

Every session is created wearing the daemon's theme, before its first output is
parsed. Wearing a theme means:

- installing its colours as Ghostty *defaults*, which answers OSC 10, 11, 12
  and 4;
- answering `CSI ? 996 n` with `CSI ? 997 ; 1 n` (dark) or `; 2 n` (light);
- when the theme *changes*, the program is running and mode 2031 is set,
  writing that same report to the program, once.

A program's own OSC override stays; resetting it returns to the theme's colour.
A snapshot carries no default colours, so it never turns the theme into an
override.

OSC 17 and 19, the selection colours, get no answer. Ghostty gives none, and
answering would mean parsing queries outside it. OpenCode asks and repaints
without them.

### 3. Which theme a session wears

The daemon holds one theme, Dark when it starts, and each session holds one.
The first `theme` on a connection is a declaration; a later one is a choice.

| Event | Daemon's theme | Sessions that change |
| --- | --- | --- |
| Declaration, no other connected Display has declared | that theme | all |
| Declaration, another connected Display has declared | unchanged | none |
| Choice | that theme | those it views, and those nobody views |
| A Display sends input to a session | that Display's | that session |
| A Display attaches, draws, resizes or leaves | unchanged | none |

Input means the bytes a Display sends for keys, paste and mouse reports. A
click in a program that did not ask for the mouse sends nothing, so it does not
count; the first key does.

**The limit with two Displays of different themes.** A terminal opened from
Display B while the daemon holds A's theme starts in A's theme until B sends
input, and a launcher's program asks before any key is pressed. A choice made
in B while its connection is down arrives as a declaration, so it waits for
B's input while A is connected.

### 4. The Display keeps a connection to the daemon

A theme chosen while no terminal frame is open still has to reach the daemon.

- The Display does not dial until it knows its saved theme. The first `theme`
  from a Light Lux is `light`.
- It then holds the connection for as long as it runs.
- When a call to `retain_only` drops at least one replica and leaves none, the
  Display closes the connection and dials again. Closing frees the daemon's
  viewers, which `docs/specs/terminal_reopen.tex` relies on. A call that drops
  nothing sends nothing, and `close()` at shutdown never redials.
- While a replica wants the link, a lost daemon is redialled every second, as
  `RedialPolicy` does.
- While none does, the delay doubles from 1 s to 30 s, and a failed dial posts
  nothing to the render thread. The loss of an open connection is posted once.
- The connection thread still wakes once a second to `stat` the socket path,
  and dials at once when the node appears or is replaced. `stat` is the same on
  Linux and macOS and needs no file watcher.
- A replica opened during the backoff dials at once and restores the 1 s rule.

### 5. Wire: one new request, version 9

| Field | Type | Meaning |
| --- | --- | --- |
| `id` | integer | request id, as for every request |
| `op` | `"theme"` | |
| `theme` | `"dark"` or `"light"` | the theme the Display wears |

The Display sends it on channel zero after every accepted hello, before any
`attach`, and again when its theme changes. The daemon replies with an empty
success. An unknown theme name or a missing field is refused. No other message
changes. `WIRE_VERSION` goes from 8 to 9. A peer on another version is refused
at hello, in both directions, and terminal frames show the refusal. The menu
helper and CLI never send `theme`.

### 6. Who owns what

| Class | File | Responsibility |
| --- | --- | --- |
| `TerminalColours` | `terminal/colours.py` (moved from `display/theme/`) | each theme's colours; installing them; its OSC 10 and 11 reports |
| `SchemeReply` | `terminal/scheme_reply.py` (new) | the native `996` callback and the `997` bytes |
| `SessionAppearance` | `pty/session_appearance.py` (new) | what one session wears; the bytes owed to its program when that changes |
| `ThemeBook` | `pty/theme_book.py` (new) | the table in section 3 |
| `ForegroundProgram` | `pty/foreground_program.py` (new) | the id, name and terminal mode of the pty's foreground leader |
| `ColourAskers` | `pty/colour_askers.py` (new) | which processes asked for the colours, noted on the reply path |
| `ThemeRequest` | `wire/stream/theme_request.py` (new) | the message |

Also touched:

- `pty/session.py`, `session_birth.py`, `core.py`, `process_port.py`,
  `terminal_child.py`: wear a theme and write what is owed.
- `pty/control_dispatch.py`, `dispatch.py`, `viewer_input.py`: feed
  `ThemeBook`. Input applies the theme before the bytes reach the program.
- `wire/stream/control.py`: register the request; version 9.
- `display/terminal/remote_pool.py`, `attachment_requests.py`, `pool_link.py`:
  declare after hello, send a change, say whether replicas want the link.
- `display/connection/terminal_link.py`, `redial_policy.py`,
  `link_requests.py`, `display/handoff.py`: the backoff.
- `display/render_loop.py`, `display/theme/lux_theme.py`: pass the theme;
  compose the moved colours.

### 7. tmux

tmux 3.4 asks its terminal for colours only when it attaches, sets no mode
2031, and takes OSC 10 and 11 reports unasked. A newer tmux sets mode 2031, so
it is sent the notice as well, before the two reports. When a session's theme changes, the
daemon writes those two reports, BEL-terminated, only if all three hold at that
moment:

1. the leader of the pty's foreground process group is tmux: `tcgetpgrp`, then
   the name from `/proc/<pid>/comm` on Linux (`tmux: client`) or `proc_name` on
   macOS (`tmux`);
2. canonical input is off and echo is off, which excludes commands such
   as `tmux wait-for` that bear the same name;
3. this same process has asked for the colours: the daemon answered an OSC 10
   or OSC 11 query while it led the foreground group.

The third is read from the replies the session's parser sends, those starting
`ESC ] 10 ;` or `ESC ] 11 ;`, so nothing parses queries. `ColourAskers`
keeps those process ids, so a client that is suspended and resumed still
counts. A tmux that never asks is never written to. The alternate screen is
not a condition: tmux with `smcup@:rmcup@` does not use it.

After a detach or a suspend the leader is the shell, so nothing is written.

**What can still go wrong.** The tmux *server* reads these bytes. If it dies or
stops reading between the check and its read, the shell reads them as typing:
it runs two commands that do not exist and prints "not found". The check cannot
close that moment. BEL matters: an `ESC \` report leaves the shell at a
continuation prompt.

**Not refreshed**, and right again after a detach and attach: tmux reached
through `ssh`, where the foreground program is `ssh`; tmux started by a script
that is itself the group leader.

Two versions have been run, both on Linux: tmux 3.4, and the newer tmux of
Ubuntu 26.04, in CI.

### 8. Commits

Each starts with the named test, failing.

1. Sessions answer in Dark. *Test:* a new session fed `OSC 11 ?` and
   `CSI ? 996 n` writes `rgb:1616/1616/1616` and `997;1n` to its program.
2. The `theme` request, version 9, and the notice. *Test:* a peer declares
   `light`; a session with 2031 set receives exactly one `997;2n` and answers
   white. The same theme again sends nothing.
3. The Display declares and keeps the link. *Test:* against a scripted daemon,
   a pool with a saved Light sends nothing before the theme is worn, then hello,
   then `theme: light`. Settling an empty pool sends nothing; dropping the last
   replica redials once; `close()` does not.
4. The idle backoff. *Test:* with no socket and no replica, delays double to
   30 s and nothing is posted; creating the socket dials at once.
5. Input and two Displays. *Test:* two peers; attaching changes nothing, input
   from each switches the session.
6. tmux. *Test:* against a real `tmux -L <private name>`, a change reaches an
   attached client, with `smcup@:rmcup@` too and after suspend and resume, and a
   program in a pane then reads the new background; after detach, while
   suspended and during `wait-for`, nothing is written. A program named tmux
   that is raw but never asked gets nothing.

Then the records: DES-138 and DES-140 consequences, `system.tex`, the ADR index
in `README.md`, this status, and a re-check of `terminal_reopen.tex` with the
redial.

### 9. Orderings that matter

| Ordering | Result | Test |
| --- | --- | --- |
| Theme changes while a snapshot is in flight | The replica installs its own theme on adopting it | restore a Light-cut snapshot into a Dark view; it answers Dark |
| Two Displays with different themes | Last choice or input wins, per session | commit 5 |
| Reconnect, same theme | No notice | commit 2 |
| Choice made while the link is down | Declared on reconnect | drop the link, choose, reconnect |
| `new` before the Display redials | Dark until the declaration, then its theme | commit 2: a session made before a `light` declaration takes it |
| Program sets 2031 just after a change | Its queries already answer the new theme; the daemon is single-threaded | commit 2 |
| tmux detaches as the theme changes | Checked immediately before the write; the remaining moment is in section 7 | commit 6 |

## Consequences

- The Display holds one socket to the daemon even with no terminal open. A
  machine with no daemon costs one `stat` a second and a dial every 30 s.
  Since PL-2663 that socket goes to the Hub's terminal relay. A new daemon socket
  no longer ends the 30 s wait, because the Display watches the relay's socket.
- A daemon run with `--no-menu` does not exit for idleness while a Display runs.
- A terminal opened between a daemon restart and the Display's redial starts
  Dark. A program there that only asks at start stays
  Dark.
- With two Displays of different themes, typing in each in turn sends a notice
  each time, as typing already resizes the grid.
- A program that dies with mode 2031 set leaves it set, and the next change
  types a report into the shell.
- 256-colour and 24-bit colours a program chooses are unchanged.

## Alternatives considered

- **Send the colours on the wire.** The daemon would have none before a Display
  connects, so it would need a second table.
- **The daemon saves the last theme, or reads `display.toml`.** A person opens a
  terminal from a Display, which has declared by then.
- **A flag saying the person chose the theme.** A later message on a connection
  already means that.
- **Put the theme on `attach` or `new`.** Drawing must not set the theme, the
  helper that sends `new` does not know it, and a change with no frame open
  would be lost.
- **Set `COLORFGBG` in the program's environment.** It cannot follow a change.
- **Send colour reports unasked to every program.** A program that does not take
  them reads them as typing.

## Evidence

Ghostty is libghostty-vt as bundled with pyghostty 0.1.4. The probe scripts are
in `.tmp/theme/` and are run with `uv run --extra display python`. `host.py`
runs a command on a private pty answered by a `tracked_terminal`, starting
Light and turning Dark.

**Ghostty alone, and with defaults installed** (`ghostty_probe.py`,
`selection_probe.py`):

```text
--- as luxd-pty makes it
OSC 10 ?           -> b''
OSC 11 ?           -> b''
OSC 4;1 ?          -> b'\x1b]4;1;rgb:cccc/6666/6666\x07'
CSI ?996n          -> b''
DECRQM 2031        -> b'\x1b[?2031;2$y'
--- Light defaults installed
OSC 10 ?           -> b'\x1b]10;rgb:1111/1111/1111\x1b\\'
OSC 11 ?           -> b'\x1b]11;rgb:ffff/ffff/ffff\x07'
OSC 4;1 ?          -> b'\x1b]4;1;rgb:b3b3/2626/1e1e\x07'
OSC 12 ?           -> b'\x1b]12;rgb:1111/1111/1111\x07'
OSC 17 ?           -> b''
OSC 19 ?           -> b''
--- program override, then new defaults
OSC 11 ?           -> b'\x1b]11;rgb:1212/3434/5656\x07'
after reset        -> b'\x1b]11;rgb:1616/1616/1616\x07'
--- defaults change with 2031 set: unsolicited bytes
b''
--- with the scheme callback (Light)
CSI ?996n -> b'\x1b[?997;2n'
```

`encode_probe.py` gives `b'\x1b[?997;1n'` for Dark. In `snapshot_probe.py` a
Light snapshot, binary or VT, holds no OSC 10 or 11, and a Dark replica of it
answers `rgb:1616/1616/1616`.

**OpenCode 2.6.4** (`--standalone`, empty private home, no prompt), on
`host.py` with the switch at 20 s:

```text
 0.51 program -> b'\x1b[?2031h'
 0.51 program -> b'\x1b]10;?\x07'
 0.51 program -> b'\x1b]11;?\x07'
20.02 --- switched to Dark; 2031 set = True
20.02 term -> program b'\x1b[?997;1n'
20.02 program -> OSC 10 and 11
20.06 program -> OSC 4;0 to 4;15, 10, 11, 12, 17 and 19
24-bit backgrounds painted while light: ('255;255;255', 107), ('238;238;238', 47)
24-bit backgrounds painted while dark:  ('8;8;8', 74), ('32;32;32', 12)
```

**tmux 3.4** on a private server. At attach it asks `CSI c`, `CSI > q`,
`OSC 10 ?` and `OSC 11 ?`. A program in the pane (`asker.py`), attached while
Light and asking again after the switch:

```text
OSC 10       -> b'\x1b]10;rgb:1111/1111/1111\x07'
OSC 11       -> b'\x1b]11;rgb:ffff/ffff/ffff\x07'
OSC 4;1      -> b''
CSI ?996n    -> b''
DECRQM 2031  -> b''
set 2031, waiting -> b''
again OSC 11 -> b'\x1b]11;rgb:ffff/ffff/ffff\x07'
```

Detached, it answers `b''`; attached again under Dark, it answers the Dark
colours (`reattach.sh`). With BEL-terminated reports written at the switch and
no re-attach:

```text
again OSC 11 -> b'\x1b]11;rgb:1616/1616/1616\x07'
```

**What the pty shows** (`foreground_probe.py`, tmux run from an interactive
`sh`):

```text
shell prompt                 leader='sh' ICANON=True ECHO=True
tmux attached                leader='tmux: client' ICANON=False ECHO=False
after detach                 leader='sh' ICANON=True ECHO=True
after suspend                leader='sh' ICANON=True ECHO=True
tmux wait-for (not attached) leader='tmux: client' ICANON=True ECHO=True
```

**The three conditions together** (`gate_probe.py`, the same tmux on a
Ghostty-answered pty, once with default settings and once with `smcup@:rmcup@`):

```text
shell prompt     tmux=False raw=False asked=False -> write=False
attached         tmux=True raw=True asked=True -> write=True
suspended        tmux=False raw=False asked=False -> write=False
resumed          tmux=True raw=True asked=True -> write=True
detached         tmux=False raw=False asked=False -> write=False
wait-for         tmux=True raw=False asked=False -> write=False
```

Both runs print these lines. The alternate screen is used in the first and not
in the second, and in both a program in the pane reads `rgb:1616/1616/1616`
after the write.

With the server stopped, the reports written and the server then killed:

```text
$ sh: 2: \x1b]10: not found
sh: 2: rgb:ecec/ecec/ecec\x07\x1b]11: not found
sh: 2: rgb:1616/1616/1616\x07: not found
```

**Not checked.** The probes here ran tmux 3.4 on Linux; the live tests also run
in CI against the tmux of Ubuntu 26.04. On macOS the process name and
the terminal mode read need a run. No model checker is run.
