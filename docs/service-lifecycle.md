# Service Lifecycle Internals

How the Lux services decide that a restarted process is ready, what they log
when it is not, and how the terminal service is wired. This is for people
working on Lux's code or debugging its services; the
[user guide](user-guide.md) covers using them.

## Display Restart Readiness

`lux display restart` requires the new process and its owned socket, plus a
successful Hub `GET /display` reply naming that same PID and its pinned
`hub_connection_id`. It then requires matching replies on that same Hub dial
and a live owned socket for three seconds, within the
30-second readiness deadline. A crash during this window fails
instead of accepting a replacement from a crash loop. The Hub must be reachable,
so start it first; `make restart` restarts the Hub before the Display. A
replacement Hub dial or a pending probe restarts the stability window; an
inconclusive slow reply alone does not prove a crash.

## Hub Restart Readiness

`lux hub restart` asks the service supervisor to restart `luxd`, then polls
every half second for up to 30 seconds. It accepts the new Hub once
`~/.punt-labs/lux/hub.pid` names a live process different from the old one;
`luxd` writes that file only after it binds its port. It then prints the new
PID and port. On timeout it reports the last state it saw.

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

## Restart Failures and launchd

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

## The Display as Lux.app

On macOS, launchd starts the Display through `~/Applications/Lux.app`, so the
Dock and Cmd-Tab show the name Lux and its icon. The app's program is a small
compiled launcher that loads Lux's own Python into its process. `DES-170` in
[DESIGN.md](../DESIGN.md) gives the reasons. Linux has no app.

The `lux display` commands look after it:

| Command | What it does with the app |
|---|---|
| `install`, `start`, `restart` | Puts the app in place if it is missing or differs from the packaged one, and updates the launchd plist to use it |
| `stop` | Keeps it |
| `uninstall` | Removes the launchd job, then deletes the app |

A `Lux.app` with another bundle id belongs to another program: Lux neither
replaces nor deletes it. When the app cannot be used, the Display runs without
it and the Dock calls it python. The command says why, and `lux.log` has a
warning.

Clicking the app while Lux runs brings the window forward. Otherwise the
launcher asks launchd to start the Display, even after `lux display stop`. If
that cannot work, an alert says what to do. Launcher failures go to the
macOS system log, not to `lux.log`.

## Terminal Service Wiring

The terminal service, `luxd-pty`, binds `~/.punt-labs/lux/pty/luxd-pty.sock` in
a private directory. Clients must have the same OS user and negotiate matching
wire and snapshot versions. Sessions survive client disconnects; stopping the
service ends them.

The Display does not dial that socket. `luxd-hub` opens a connection to the
Display's socket for terminal bytes and, when the Display uses it, a connection
to the service, and copies between them. It keeps one spare open for as long as
it runs, so terminals need both services. If either leg is missing, a terminal
frame names the Hub and says it is disconnected; neither the Display nor the Hub
starts the service.
Set `LUX_PTY_SOCKET` in the Hub's environment to forward to a different socket;
setting it on the Display has no effect. Closing the Display releases its views
and connection, not the service or its shells.

A Hub restart closes the forwarded connections without stopping the shells.
The Display shows a disconnected banner and drops keystrokes during the outage.
It automatically redials the replacement Hub, reattaches to the same session,
and restores scrollback and output from a full checkpoint before live I/O
resumes (PL-2664). The terminal service discards the old viewer when its forwarded
connection closes.

The terminal stream crosses machines the same way as the Hub's Display
connection: over the direct mutual TLS link or an SSH-forwarded socket (see
[the remote display guide](guide-remote-display.md)).

Output is credit-controlled per viewer: a stalled viewer receives a fresh
snapshot instead of an unbounded backlog.

For an isolated foreground instance with its own socket, run:

```bash
uv run --extra terminal luxd-pty --socket /tmp/private-lux-pty/p.sock
```

## A Second Lux Under One Account

To run a Lux that shares nothing with your installed one, such as a branch build,
give it its own home folder and Display socket, and give its Hub its own port.
From a checkout with its `.venv` built:

```bash
bin=$PWD/.venv/bin
mkdir -m 700 /tmp/lux-second /tmp/lux-second/home
export HOME=/tmp/lux-second/home
export LUX_SOCKET=/tmp/lux-second/display.sock
unset LUX_PTY_SOCKET

"$bin"/luxd-hub --port 8499 &
"$bin"/luxd-pty &
"$bin"/luxd-display &
```

| Setting | What it separates |
|---|---|
| `HOME` | State under `~/.punt-labs/lux/`: the `hub.port` and `hub.pid` files, `logs/lux.log`, the terminal service's socket, saved window and Room state, and telemetry |
| `LUX_SOCKET` | The Display's socket, and the pid and lock files beside it |
| `--port` | The Hub's loopback port; 8430, the default, is your installed Hub's |
| `unset LUX_PTY_SOCKET` | A shell in a Lux terminal has it set to the installed terminal service, which the second Hub would then forward to |

Run `lux` commands with the same settings. `"$bin"/lux hub status`,
`"$bin"/lux status`, `"$bin"/lux ping` and `"$bin"/lux terminal status` then
report the second Lux. Stop it by ending the three processes you started. Do not
use the `install`, `start`, `stop`, `restart` or `uninstall` commands of
`lux hub`, `lux display` or `lux terminal` here: they manage your account's one
set of system services.

The Hub on the default port, 8430, always writes `hub.port` and `hub.pid`. A Hub
on any other port that starts while another with the same `HOME` is running
leaves them alone, serves only on its own port, and logs the other's pid and port
in `lux.log`. It does not publish later either, so stop the other one and restart
it. Files left by a Hub that crashed are replaced.

One Hub carries the terminals of one terminal service. A second service on the
same Hub is listed as **Terminals (2)** and leaves the first one's windows alone,
but a terminal opened from it shows "unknown session". Give it its own Hub, as
above.
