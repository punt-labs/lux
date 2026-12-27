# ADR-0011: Terminals stay open when Lux is upgraded

- **Status:** ACCEPTED (operator, 2026-12-26)
- **Date:** 2026-12-26
- **Tracker:** PL-2440, PL-2441
- **Builds on:** ADR-0007, ADR-0008, ADR-0010, DES-103, DES-106, DES-107,
  DES-109, DES-138, DES-139, DES-145, DES-148, DES-150
- **Amends:** ADR-0007 ("crash survival does not imply upgrade survival"),
  DES-148 and DES-150 ("the terminal daemon restarts once, which ends its
  sessions"), and `terminal-lifecycle.md` section 3 (daemon restart).

## Context

Installing a new Lux restarts `luxd-pty`, the terminal daemon. That ends every
program in every Lux terminal. The requirement: take a new build and find each
terminal in the same frame and Room, with the same program running and its
screen and scrollback intact, without doing anything.

## Decision

**The daemon replaces its own code with `exec`.** It keeps its process id, keeps
the pty masters, the listening socket and the lifetime lock open across the
call, and passes the rest of its state in an unlinked private file.

The programs stay children of the same process, so their exit statuses can
still be collected. `launchd` and `systemd` see no restart, the socket never
goes away, and the same code runs on macOS and Linux.

### Why the other options lost

| Option | Why it lost |
|---|---|
| B. Pass the masters to a successor over `SCM_RIGHTS` | The programs are not the successor's children, so it cannot collect their exit statuses. The launcher hold rule (DES-139) needs them. The supervisor also sees its main process exit: `systemd` then kills the unit's control group. |
| C. A small holder process owns the ptys | It is a second supervised service on both platforms, with its own protocol and versions. Upgrading the holder ends the terminals again. Its one advantage, surviving a daemon crash, is not required. |
| D. `systemd` descriptor store | `launchd` has no equivalent. It keeps descriptors, not the parent relation, so exit statuses are still lost. |

B's real strength is that a successor proves it can start before the old daemon
gives anything up. A gets the same proof from a rehearsal (below).

## How the hand-over works

### Trigger

The daemon writes `~/.punt-labs/lux/pty-owner.json` at start: its pid, the
hand-over format it writes, and its build. The restart command checks that the
pid matches the socket's peer, then sends `SIGUSR2`. A signal is used because a
control request is gated by the hello, which refuses a different wire or
snapshot version, and that is the upgrade case. The daemon writes the outcome
and its reason to `pty-handover.json`, which the command waits for and prints.

A daemon without `pty-owner.json` is never signalled: unhandled `SIGUSR2` kills
a process.

### Steps

1. **Rehearse.** The old daemon writes the record and runs the installed
   `luxd-pty` (the path the supervisor starts) with `--rehearse <fd>`. The
   candidate imports the whole daemon and restores every screen. It touches no
   pty or socket, and the old daemon keeps serving. A non-zero exit or a 20 s
   timeout refuses the hand-over.
2. **Capture** the final record and stop reading the ptys. Finish exited
   sessions. Flush and close log handlers: `exec` runs no exit hooks. Mark the
   masters, listener, lock and record inheritable, and block `SIGTERM`,
   `SIGINT` and `SIGUSR2`.
3. **Stop the menu helper**, last, with `SIGKILL`, so it cannot run its clean-up
   and clear its windows.
4. **Exec** the installed `luxd-pty` with `--adopt <fd>`. Viewer and watcher
   connections are close-on-exec, so clients see them end only now.
5. **Adopt.** The new build rebuilds its sessions, marks every inherited
   descriptor non-inheritable again, installs signal handlers, unblocks, starts
   a new helper and serves.

A failed capture changes nothing. An `exec` that returns an error leaves the old
daemon serving: it restores the flags and mask and restarts the helper.

If adoption itself fails, after the rehearsal passed, the process exits and its
terminals end, as they do on every upgrade today. The supervisor starts a fresh
daemon, and the log says why. The rehearsal runs the same restore code on the
same kind of record, so this should be rare.

### What is handed over

| State | Notes |
|---|---|
| Session ids | The boot value and the next number, so `t<boot>.<n>` is unchanged and never reused (DES-106). |
| Names | Birth, typed and followed names, launcher flag, number (DES-148, DES-150), and the follower's leader, title and command. |
| Launcher | The `Launcher` resolved at birth, and the request. |
| Hold state | `running` or `held`, the start, status-known and terminal-closed times (`monotonic` survives `exec`), exit code, reap and kill deadlines (DES-139). |
| Start report | "Never started", or the report pipe itself while it is still unread (`start_report.py`). |
| Process | pid; the master, which a held session has already closed; whether it reached end of file (`holder.py`). Also processes still being ended. |
| Screen | Grid size, output position, and a Ghostty binary snapshot: both screens, history, unfinished escape sequence, title and modes. |
| Theme | The daemon's theme, and whether a program asked for colour reports (DES-138). Displays declare theirs again on reconnect. |
| Input | Bytes accepted and not yet written to the pty. |
| Token ledger | Token memory and launch record, so a retried `new` returns the same terminal. |
| Runtime launchers | Entries registered at run time; `terminals.toml` is read again. |
| Descriptors | Listening socket with its node identity, lifetime lock. |

Not handed over: viewer connections and their queued output (each gets a fresh
snapshot), watch subscriptions (the helper reconciles) and the 30 s finish
deadlines (restarted).

### What survives `exec`, and what must be handled

| Item | Behaviour | Handling |
|---|---|---|
| pty masters | `os.forkpty` leaves them inheritable (observed) | Set the flag explicitly both ways. |
| Listening socket | Python creates it close-on-exec | Mark inheritable. Clients that dial during the gap wait in the backlog. |
| Lifetime `flock` | Held while its descriptor is open | Inherit it. The adopting daemon skips stale-socket clean-up. |
| Threads | All die | The daemon is single-threaded; the menu helper is a separate process. A test asserts one thread. |
| Signals | Handlers reset; mask and pending signals survive | Block before, install, unblock. |
| Ghostty memory | Lost | Snapshot, then register the reply and title callbacks again. |
| Exited children | Stay zombies until this pid waits | The new code collects them. |
| Python code on disk | Replaced by the installer under the old daemon | The daemon imports the whole hand-over path at start. |

### Output, input and exits during the gap

Nobody reads the ptys, so output waits in the kernel. A program that fills the
buffer blocks until the new code reads. Nothing is dropped. A program that exits
stays a zombie, its last output readable, until the new code collects both.

Keys typed while a terminal shows as reconnecting are not sent. This is
existing Display behaviour.

## When a build cannot take over

The rule: a build that cannot read the record is refused before anything stops.

| Case | What happens | What the user sees |
|---|---|---|
| New build does not import, crashes, or is too old to know `--rehearse` | Refused; old daemon keeps running | The command says why the new build cannot take over, and that the programs are still running. |
| New build cannot read the hand-over format (downgrade, or a dropped format) | Refused, as above | As above. Readers must accept every earlier format and ignore unknown keys. |
| Ghostty snapshot version differs | Refused, as above (see "Left for later") | As above. The command names the terminal engine change and how to take it: `lux terminal restart --end-programs`. |
| Stream `WIRE_VERSION` differs | Hand-over proceeds; it does not depend on the wire | `make restart` restarts the Display too. A Display left old shows the existing "Run `lux display restart`" text until restarted. |
| A screen cannot be captured (unfinished sequence over 64 KiB) | Keep reading for up to 5 s; then refuse | The command names the terminal and says to retry. |
| Adoption fails after a passed rehearsal | The terminals end and a fresh daemon starts | Their frames close, as on an upgrade today. The command says how many ended and why. |
| One session fails to restore | It keeps its program; its screen starts blank | One line in that terminal saying the screen could not be restored. |

After a refusal the old daemon keeps the code it loaded, but anything started
after the install is the new build: the command line, a Display restarted by
hand, and the menu helper if it crashes (`menu_process.py`). A new helper with a
different wire or snapshot version is refused by the old daemon. New terminals
and window updates then fail until a hand-over succeeds; running programs and
open windows are not ended. The next restart command tries again.

## Frames, Rooms, Display, Hub and helper

Frame ids are `terminal-<session id>`, the ids are unchanged, and the helper's
Hub identity carries no pid. So places keyed by frame still apply (DES-145).

- **Display running.** Replicas go `DISCONNECTED`, showing a status line in
  place of the screen, then attach again by id. The listener accepts nothing
  until adoption finishes, so no attach is answered "unknown session".
- **Old windows.** Killing the helper drops its listen leg, which starts the
  owned-frame grace (DES-109, 5 minutes). The new helper declares the same
  identity, which cancels it. A clean helper stop must not be used: it clears
  the windows, and a cleared frame loses its place.
- **Hub restart.** The Hub forgets all scenes. The helper resyncs and shows them
  again under the same ids. The Display treats a frame that disappears this way
  as lost, not closed, and gives it its place back. This needs a test; it has
  not been run.
- **Display restart.** The new Display reads `rooms.json` and attaches by id.

## What the commands do

| Command | Before | After |
|---|---|---|
| `make restart` | Ends every terminal. Refuses to run inside a Lux terminal. | Terminals keep their programs, frames and Rooms. Each pauses briefly. May run inside a Lux terminal. A refused hand-over stops it before the Hub and Display restart. |
| `lux terminal restart` | Ends every terminal. | Hands over. Prints how many terminals were kept. |
| `lux terminal restart --end-programs` | Does not exist. | Ends every terminal at once and prints how many and which. No prompt: the option is the user's explicit choice. Refused inside a Lux terminal, as is any restart that ends programs, including the first upgrade: it would kill its own shell halfway. Succeeds only once a new daemon serves the socket; if none does within 30 s it fails, says what ended, and names the log. |
| `lux terminal uninstall` | Ends every terminal silently; stays off. | Same, and says how many it ended and which. There is no `lux terminal stop` command. |
| `install.sh` upgrade | Leaves the daemon old and warns. | Hands over. |
| `lux terminal install` while running | Leaves the daemon alone. | Unchanged. |

A daemon the supervisor did not start is never reported as ended. A restart that
needs the supervisor is refused and names the process; `uninstall` removes the
registration and says that process is still running.

The hello refusal text and `install.sh` stop saying that a restart ends
programs, except where it still does.

The Linux unit and macOS plist are not re-read by `exec`. A release that changes
them says so and needs `--end-programs`.

## Not covered

- **A daemon crash** still ends the terminals. So do logout, reboot and
  `systemctl stop`, and a new build that fails after its rehearsal passed.
- **The first upgrade to this build ends the terminals once.** The daemon
  installed today cannot hand over. Programs inside tmux survive.

## States and invariants

```text
SERVING -> REHEARSING          SIGUSR2
REHEARSING -> SERVING          refused (exit, timeout, format)
REHEARSING -> COMMITTING       rehearsal passed
COMMITTING -> SERVING          capture failed or exec returned an error
COMMITTING -> ADOPTING         exec
ADOPTING -> SERVING            adopted
ADOPTING -> ENDED              adoption failed; the supervisor starts afresh
any -> ENDED                   SIGTERM or SIGINT
```

No model checker was run (operator ruling). Each invariant gets a test:

| Invariant | Test |
|---|---|
| Masters stay open until the program ends or the user asks | Every refusal, failed capture and failed `exec` leaves each pid running. |
| One daemon owns the socket throughout | A second daemon is refused the lock during rehearsal and after adoption. |
| Every record field round-trips | Capture, adopt, capture again, compare. |
| No output lost or repeated | A numbered flood across a hand-over arrives complete and in order. |
| Exit status is kept | Programs exiting before, during and after `exec`; a failed launcher is still held. |
| Ids never reused | A `new` after adoption gets the next number. |
| A token starts one shell | A `new` retried across a hand-over returns the same id. |
| A broken or older candidate changes nothing | Candidates with a syntax error, a missing import, no `--rehearse`, a newer format, another Ghostty version. |
| The daemon is found by name | `pgrep -x luxd-pty` finds it after a hand-over. |
| The helper dies only for an `exec` | A failed capture leaves the same helper pid. |
| Stop wins | `SIGTERM` in each state ends the daemon. |
| Frames and Rooms are unchanged | Demo stack: screenshot before and after a hand-over, with Hub and Display restarts. |
| Master descriptors never reach another program | A new terminal's program holds no other master. |

## Experiment

Run on Linux, CPython 3.13.13. The script held three programs on ptys, a
listening socket and a lock, snapshot a screen with `punt_lux.terminal`, tried
three broken candidates, rehearsed, and ran `exec` into its own `--adopt` path,
which read nothing for 3.5 s. Script (not committed):
`.tmp/claude-1000/s/331950258990/scratchpad/survive/daemon.py`.

```text
$ TMPDIR=/tmp nice uv run --extra display python .../survive/daemon.py
old: pid 215045 threads 1
old: forkpty master inheritable=True
old: listener inheritable=False
old: rehearsal of syntax-broken.py -> exit 1
old: rehearsal of import-broken.py -> exit 1
old: exec of a missing build raised No such file or directory; still here
old: rehearsal of this build -> exit 0
new: pid 215045 masked={<Signals.SIGTERM: 15>}
new: flock still held: True
new: inherited listener accepted a client
new: short exited in the gap, unreaped status=7
new: restored screen tail: ['before-59', 'before-60', 'RED']
new: long pid 215046 got 23 bytes, tail ['during-gap', 'after-gap'], exit 3
new: short pid 215047 got 18 bytes, tail ['short-last-words'], exit 7
new: flood pid 215048 got 1488907 bytes, tail ['199999', '200000', 'flood-done'], exit 0
new: flood lines complete and in order: True
```

`RED` is the end of an escape sequence cut in half before the snapshot and
finished after it. A second script, `carry.py`, restored a binary snapshot:

```text
binary: title='my-title' bracketed_paste=True
binary: total rows 501 -> 501
```

Not tried: macOS at all (`exec` under `launchd`, descriptor inheritance,
`waitid` with `WNOWAIT`, the socket peer pid after `exec`); `exec` under a real
`systemd` unit; the real daemon, Display or Hub; the length of the pause with 16
full histories.

## Units of work

Each merges on its own, in this order. A macOS run comes before a release.

1. **Stop leaking masters between terminals.** A new terminal's program today
   inherits the masters of earlier ones (observed with `PtyHolder`: the second
   program holds `/dev/ptmx`). Closing a master then does not hang up its
   terminal while that program lives.
2. **Hand-over**: record, rehearsal, `exec`, adoption and quiet helper stop.
   `lux terminal restart` uses it and gains `--end-programs`. Both print how many
   terminals were kept or ended, and which (PL-2441). Includes the Frames and
   Rooms demo, with Hub and Display restarts.
3. **`make restart` and `install.sh` hand over.**

## Left for later

- **Carrying the screen across a Ghostty upgrade.** The operator ruled
  (2026-12-26) that such an upgrade is taken automatically: programs keep
  running, the screen and history carry over as text, and each terminal says it
  was upgraded. The change that next raises Lux's Ghostty version builds this.
  Until then a different version is refused and the old daemon keeps running.
- **Recovering from a failed adoption** by holding the terminals and retrying. A
  trial script showed it works. It needs a holder program, retries, and a
  protocol change so frames keep their Room while no helper runs.

## No confirmations

The operator ruled (2026-12-26) against confirmation steps. No restart command
asks a question or needs a second run. Each prints what it kept or ended. The
first install with this change ends the terminals once and says so.
