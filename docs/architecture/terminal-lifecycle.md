# Terminal session lifecycle

Governed by DES-106 (the daemon's sessions) and DES-109 (what a frame's ×
does). Formal model: [`docs/specs/terminal_lifecycle.tex`](../specs/terminal_lifecycle.tex), with
six fidelity variants beside it.

## Abstract

A terminal is a program held by `luxd-pty`, shown by a Hub scene, painted by a
Display replica. This document says which process owns each part of that life
and what happens at each step, from the menu click that starts a shell to the
removal of its window.

## Decisions consulted

| ADR | How this design uses it |
|---|---|
| DES-022 | Frames and the World menu are the user's workspace; terminals are frames. |
| DES-037 | Model style: z-spec, ProB, fidelity variant. |
| DES-056 | A frame dies with its scene. Exit removes the scene, so the frame goes. |
| DES-058 | A menu item is a session's callback. The menu has one entry, `New terminal`. |
| DES-059 | One menu model, two projections. No second menu source. |
| DES-061 | Menu entries are push-reachable: the helper holds a listen leg. |
| DES-099 | A repeat click must not no-op. `New terminal` registers no `frame_id`, so each click creates a fresh session and window. |
| DES-106 | The daemon holds many sessions; `new` creates and `attach` resumes. |
| DES-109 | Dock (–) is a local Display action; × runs the frame's declared end action through the Hub. |

## 1. Who owns what

| Process | Owns |
|---|---|
| `luxd-pty` | Shells, session ids, labels, the state of each session, removal. |
| Terminal helper (child of `luxd-pty`, a Hub client named `luxd-pty`) | The `New terminal` menu entry and the Hub scenes for terminal windows. Never touches a PTY. |
| Hub | Stores the helper's scenes and delivers clicks. Holds no terminal state: no session, id or label. |
| Display | One replica per terminal element. Never creates a session. |

The helper is a *client* of its daemon, over the daemon's local socket,
authenticated by same-user peer credentials. The Display does not dial that
socket. Each Hub dials the Display a second time, with a `terminal` connect,
and pipes that stream to one connection to its own daemon
(`hub/terminal_tunnel.py`). The tunnel copies bytes both ways without reading
them, so the stream protocol runs between the Display and the daemon. The Display
asks for a session only on its owning Hub's stream. The Display admits the dial
through the same identity gates as a Hub's content connection, the daemon leg
checks same-user peer credentials, and the Hub closes one leg when the other
ends.

## 2. Identity

A session has an **id** and a **label**.

- The id is daemon-assigned and opaque: `t<boot>.<n>`, `boot` a random value
  fixed at daemon start, `n` a counter. An id is never reused, not even after a
  daemon restart.
- The label is what a person calls the session, `Terminal <n>` by default.
  Labels are unique among live sessions on the daemon.
- Every scene element, every `attach`, every replica is keyed by the **id**, so
  a stale reference cannot name a different shell.

## 3. State machine

Session states in the daemon: `running`, then `held` or `exited`, then removed.
(`failed` and `closed` are internal cleanup states.)

A `held` session is one whose launcher's program failed. It keeps its frame and
screen until the user closes it. It exits non-zero, or is
hung up for outliving its terminal by 1 second, or never started (its directory cannot be entered, or its shell cannot be run).
Apart from that last case, a shell (a
session with no command) is never held, nor is a program ended by Ctrl-C.
`held` sends no `CLOSE` and no `ended`, takes no input, still resizes, keeps its
label, counts toward the 16 sessions and can be attached to.

| Transition | Trigger | Owner | Effect | Who learns, and how |
|---|---|---|---|---|
| new | A click on `New terminal` (a `new` request) | daemon | Spawn the login shell, assign an id and label. Fails when the daemon already holds 16 sessions or the label is live. | Watchers get `created`. The helper gets the id in the reply. |
| show | `created` event | helper | Install scene `terminal-<id>`, titled with the label; the frame has the same id. | Hub pushes the scene; Display builds a replica and attaches. |
| resume | Display (re)attaches by id | daemon | Attach a viewer to the running or held session; send a snapshot. Refuses an unknown, exited or failed id. Never spawns. | A refusal is not retried: the replica shows the failure until its scene goes. |
| PTY closes | The program's terminal closes | daemon | Nothing is signalled and nobody is told; the session still reads `running` until the status is known, at most 1 second. | None. |
| exit | The status is known and the session is not held, or `kill` | daemon | State `exited`; the screen ends with `[process exited]`; every viewer gets `CLOSE{reason: exited}`; watchers get `ended`. | Replica goes `EXITED`; the helper acts next. |
| exit or hold, terminal open | The status has been known for 1 second and a child of the program still holds the terminal | daemon | The same rule applies. Output from that second is shown first. A child in the program's process group gets SIGHUP when the program exits and SIGKILL 0.3 s later; a child in a group of its own survives. | As for exit or hold. |
| hold | The status is known and the program failed | daemon | State `held`; the screen ends with `[process exited: status N]`, or `[process exited]` for a hang-up. A death by signal reads as a shell reports it (128 + the signal). | Viewers see the notice as output. |
| remove window | `ended` event | helper | Clear scene `terminal-<id>`; DES-056 removes the frame. | Hub pushes the removal; the Display drops the replica (section 5). |
| remove session | Every viewer has been sent `CLOSE`, or has gone, or 30 s have passed | daemon | Delete from the session map; the label is free. Does not wait for the helper. | Nobody needs to learn: the id is dead. |
| dock | The user clicks – on the frame | Display | The frame is `DOCKED` instead of `ON_SCREEN`. Local; the Hub never hears of it, and content is untouched. | None. |
| × | The user clicks × on the frame | Display, Hub, helper | The Display sends the frame-end event to the Hub. The window's frame is `owned` with end action `owner`, so the Hub relays the event to the helper, which asks the daemon to kill the shell. While the helper has no listen leg, the Hub removes the window itself and owes the helper the end. | The shell ends as in exit; the Hub pushes the removal; the Display drops the replica. |
| viewer reconnect | The socket drops and returns | Display | Replica goes `DISCONNECTED`, then re-attaches by id over its Hub's stream; if the session is gone it fails as in resume. | Status line. |
| watch lost | The helper's watch socket drops or overflows | helper | Re-dial; reconcile (below). | None. |
| Hub restart | The Hub loses its scenes | helper | Reconcile against the daemon's list. | Until a window reappears, the Display keeps its frame as unavailable and discards input (DES-166). Windows of running and held sessions reappear. The tunnel closes both legs, and the daemon's PeerBook drops the old viewer. Replicas go `DISCONNECTED` and discard input until the new Hub dials and the Display reattaches to the same session. A full checkpoint restores scrollback and output before live I/O resumes (PL-2664). The shell stays in `luxd-pty`, with one Display viewer after reattach. |
| hand-over | `lux terminal restart` (SIGUSR2) | daemon, helper | The daemon rehearses the installed build on its record, then replaces its own code with `exec` (ADR-0011). Every session keeps its id, program, screen and names. The helper is killed without clean-up just before, and the new one declares the same identity, which cancels the grace of DES-109. A refusal changes nothing. | Replicas go `DISCONNECTED`, then attach again by id. |
| daemon restart | supervisor (`--end-programs`, or a daemon that cannot hand over) | daemon, helper, Hub | Every shell the restart can end ends (SIGHUP, then SIGKILL to the shell's process group after a grace period). A shell that survives SIGKILL, such as a process in uninterruptible I/O, keeps running; the daemon logs its pid and exits with a failure status. New boot value. The helper restarts with the daemon. On a clean stop the helper removes the windows it shows before it exits, bounded at 0.2 s; if the Hub does not answer in that time the helper logs "Terminal windows left behind at shutdown" and exits, and those windows are handled as after a kill. When the daemon and helper are killed instead, the old helper's listen leg goes and the Hub arms the owned-frame grace of DES-109, 5 minutes by default (the Hub's operator sets another period in seconds with `LUX_OWNED_FRAME_GRACE_SECONDS` in the Hub's environment; an owner cannot; the Hub reads it once at start, and when it is not a positive number it logs a critical record naming the variable and the value and exits with status 1). What happens next depends on the new helper's identity. A new helper that declares a different identity leaves the countdown running: the old windows leave the Hub no later than the grace period plus one sweep interval (the expiry sweep wakes at least once a second, so one second) after the old leg went. A new helper that declares the same identity cancels the countdown when it connects, and removes the windows of sessions that are not running when it reconciles, normally within seconds. If reconciliation fails (the Hub is unreachable or refuses a request), the helper retries after 2 s, doubling to 30 s while the same failure repeats, and the old windows stay until a retry succeeds; no countdown runs meanwhile, and if that helper departs first, the grace counts from its departure. The supervisors pass the Hub no environment, so a variable exported in a shell never reaches a supervised Hub. On Linux, add a drop-in with `systemctl --user edit luxd-hub` containing `[Service]` and `Environment=LUX_OWNED_FRAME_GRACE_SECONDS=60`, then `lux hub restart`; the drop-in survives `lux hub install`. On macOS, `launchctl setenv` does not reach the job, and `lux hub install` generates the plist without an `EnvironmentVariables` key. A hand-added `EnvironmentVariables` dictionary in `~/Library/LaunchAgents/com.punt-labs.luxd-hub.plist` reaches the Hub only after the job is loaded again: `lux hub restart` is a `launchctl kickstart -k`, which restarts the job with the environment it was loaded with, so run `launchctl bootout gui/$(id -u)/com.punt-labs.luxd-hub` then `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.punt-labs.luxd-hub.plist`. The next `lux hub install` writes the plist again without the dictionary. Running `luxd-hub` in a shell with the variable exported also works. | Replicas go `DISCONNECTED`, then fail on re-attach (`unknown session`). Windows of the old instance leave the Hub as above. |

Closing the window ends the session, held or running: the daemon reports `ended`
and the helper clears the scene.

**Which windows are the helper's.** `refresh` reads the Hub's scene list and
counts a `terminal-<id>` scene as the helper's when it has an owner and every
owner is the same Hub client as the helper (the same connection id, so a
declaration that differs only in the friendly name, as an older release's, still
counts). A scene with no owner, or with any other client among its owners, is
never touched: another terminal daemon on the same Hub may still hold its shell.
The reconcile below closes the helper's windows that no running or held session
backs.

**Reconcile.** On every connect of the watch socket, and after every overflow,
the helper sends `list` only after the daemon acknowledges its `watch`
subscription, not merely after the socket connects. This barrier prevents an
exit between connect and subscribe from being missed. The helper buffers events
while it acquires and applies the list. The list is a snapshot of the running and held
sessions; applying it adds buffered creations, takes buffered renames and removes
buffered exits, and an exit wins over any other event for the same id. A window
whose title differs from its session's label is shown again with the new title,
unless the Hub has quarantined it. Watch loss invalidates a pending snapshot and
requires another reconcile. This is why a lost event cannot strand a window or
leave it with an old name.

**The watch.** A `watch` request turns a connection into an event subscriber.
The daemon queues `created`, `renamed` and `ended` events per watcher in a
bounded queue; overflow drops the watcher, which re-dials and reconciles. An event carries no
content, only `{event, session, label}`. A watching connection cannot attach,
and a connection with viewers cannot watch.

### Invariants

Numbers match the model.

- **I1.** A scene is attachable (names a running or held session), or its `ended` notice
  is in flight, or the helper is known out of sync.
- **I2.** A replica streams from the shell its element names. A resume never
  swaps in another.
- **I3.** At most one live shell per name, and per id.
- **I4 (transient).** After a daemon restart a replica may be `ready` for a
  vanished id until its stream drops. This is allowed. What is not allowed is an
  exit leaving it, which `remove session` prevents by sending `CLOSE` first.
- **I5.** No deadlock.
- **I6.** No cached replica of a dead shell shadows a scene that names a live
  one. Ids are never reused and a replica is released when its element goes
  (section 5).

## 4. Scenes and menu

| Thing | Value |
|---|---|
| scene id | `terminal-<id>` |
| frame id | `terminal-<id>` |
| element | `terminal` with `session=<id>` |
| title | the session label |

One terminal, one scene, one frame. The menu is the Services entry for
the helper's identity, `luxd-pty`, which declares the friendly name Terminals:
one item, `New terminal`, under Services, its host, Terminals. The helper
uses REST for menu registration and scene writes (`LuxClient`) and the
WebSocket `/ws` listen leg for callbacks (`LuxHubClient`), not MCP. It
registers the entry again after every handshake.

## 5. How the Display learns

The Display learns of an exit from the stream's `CLOSE` and then from the scene
removal that follows `ended`. When a terminal element leaves the Display's
scene replica, the pool releases its replica (`RemotePool.retain_only`), so a
replica lives exactly as long as an element names it. When no replica is left,
the idle connection to the daemon is closed, which frees every viewer bound to
it. A replica in a terminal phase (`FAILED`, `CLOSED`) keeps its status on
screen until its element goes; re-attaching is a new scene's job, never a retry
loop's.

A Hub that goes away says nothing about its shells. When another Hub's
manifest would sweep a terminal of a Hub that is not connected, the Display
keeps the frame instead: it keeps its space, selection and keyboard, reads no
input, and names the host it lost. It leaves when its own Hub removes it or the
user closes it, and is replaced in place when that Hub, restarted, shows the
same terminal. The Display knows it by the host and by the persistent instance ID the Hub
keeps in its state directory and declares on connect, so another Hub on the same
host cannot take its place (DES-166).

If input may have been lost, the Display pauses typing rather than sending
more keys into a shell that may contain only part of a line. It overlays a
quiet “Typing paused” line without resizing the terminal. Inspect the
terminal, then use Ctrl+Shift+Space to resume it explicitly. A Hub restart
preserves that terminal's pause state; a new Display pauses terminals that
were already running.

A docked frame keeps its replica attached, so a live session keeps streaming
and keeps its scrollback.

## 6. Daemon CLI

`lux terminal install | uninstall | restart | status` manage the daemon on this
machine. `install` registers and starts it with the supervisor; `uninstall`
stops it and ends its shells; `restart` preserves sessions on a successful
handover unless `--end-programs` is given; `status` reads state and starts
nothing. The daemon management CLI does not list or end individual sessions;
those are operations of the terminal stream protocol.

## 7. Formal model

[`docs/specs/terminal_lifecycle.tex`](../specs/terminal_lifecycle.tex).

**The specification with held sessions is unproven.** The verifier below has not
been run on it. The goals, variants and results in this section describe what it
checks, not what has been checked. The held-session goals are listed in
[`terminal_lifecycle_coverage.md`](../specs/terminal_lifecycle_coverage.md).

The checks are `scripts/models/verify_terminal_model.sh` from the repo root (it runs fuzz
on the lifecycle files, then
`probcli FILE -model_check -nodead -p DEFAULT_SETSIZE 2 -goal '<predicate>'`;
a plain `-model_check` passes on the buggy variants too, because they violate
safety goals, not deadlock-freedom). `make check-models` runs the verifier. It
is not part of `make check` and does not run on a push or a PR; run it when a
model changes, locally or from Actions > Models > Run workflow.

The model has a `replica` map (the Display's cache, keyed by name and shell)
and a `used` set (names ever issued). `HelperEnded` and `HelperSync` release
every replica whose scene is gone or changed; `DropReplica` is the same
release on its own. `listed` holds the acquired snapshot and `sync=listing`
marks the interval before buffered-event replay. Individual helper event
handlers wait until replay completes; daemon operations remain enabled.
`watch` explicitly tracks `wnone`, `wpending` and `wacked`.
`HelperSubscribe` sends the request, `HelperWatchAck` acknowledges it, and
only `wacked` buffers daemon events and enables `HelperList`. Initialization,
watch loss and daemon restart require subscription and acknowledgment before
listing again. The model covers one daemon.
`stalled` holds the names of sessions that have a viewer which has stopped
taking output. `ViewerStalls` adds a name. `DaemonRemove` refuses a stalled
name, because CLOSE follows a viewer's last byte and cannot be sent while the
viewer holds unsent output. `FinishDeadline` is the timeout transition: a
finished session with a stalled viewer has its unsent output abandoned
(`ViewerFlow.abandon_unsent`, called by `SessionRoster.sweep` once the 30 s
grace of `FinishDeadlines` is spent), CLOSE goes out and the name leaves
`stalled`. The timer is abstracted to the guard `dstate(n)=exited`. A daemon
restart clears `stalled`.
`ReplicaAttach` requires a session that is not exited, and `ReplicaRefused`
covers exited
shells as well as absent or mismatched ids. `HelperLoseEvents` cannot fire
when the watch is already lost and both event sets are empty.

Goals, each an unreachable bad state in the intact model:

- I1, visible implies attachable or being removed:
  `#n.(n:dom(scene) & sync=synced & not(n:dom(daemon) & daemon(n)=scene(n) & dstate(n)/=exited) & (n|->scene(n)) /: endedEv)`
- I2, resume never swaps:
  `#k.(k:dom(bound) & bound(k)/=prj2(NAME,SHELL)(k))`
- I3, one live shell per name (by construction; a sanity check):
  `#(a,b).(a:dom(daemon) & b:dom(daemon) & a/=b & daemon(a)=daemon(b))`
- I6, no stale replica shadows a live scene:
  `#n.(n:dom(scene) & n:dom(daemon) & daemon(n)=scene(n) & dstate(n)/=exited & #s.(s:SHELL & (n|->s):dom(replica) & s/=scene(n)))`
- I7, when synced with no pending events, every running or held session has a scene:
  `sync=synced & createdEv={} & endedEv={} & #n.(n:dom(daemon) & dstate(n)/=exited & not(n:dom(scene) & scene(n)=daemon(n)))`
- I8, every cached replica matches a current scene element:
  `#(n,s).(n:NAME & s:SHELL & (n|->s):dom(replica) & not(n:dom(scene) & scene(n)=s))`
- L1, no finished session outlives its deadline: whenever a finished session
  is held by a stalled viewer, `FinishDeadline` is enabled for it. A CTL
  property, not an unreachable state:
  `AG({#n.(n:dom(daemon) & dstate(n)=exited & n:stalled)} => EF(e(FinishDeadline)))`.
  The state it guards (`#n.(n:dom(daemon) & dstate(n)=exited & n:stalled)`) is
  meant to be reachable in the intact model, so that the property is not
  vacuous; the deadline is the only transition that releases it.

I8 is a safety check because scene removal and replacement release replicas
atomically in this model. It catches an orphan without waiting for name reuse;
`DropReplica` does not make a stranded copy an acceptable transient.

| Variant | Removes | Goal reached |
|---|---|---|
| `terminal_lifecycle_cache_leak_buggy.tex` | Replica release, and the never-reuse guard | I6 and I8 |
| `terminal_lifecycle_exit_leak_buggy.tex` | Helper clears scene on `ended` | I1 |
| `terminal_lifecycle_swap_buggy.tex` | Resume checks the shell, and the never-reuse guard | I2 and I6 |
| `terminal_lifecycle_no_deadline_buggy.tex` | `FinishDeadline` (its guard is false) | L1 |
| `terminal_lifecycle_held_reconcile_buggy.tex` | Reconcile counts a held session as live | H3 |
| `terminal_lifecycle_early_sweep_buggy.tex` | The sweep waits for the status | A held session sent `CLOSE` |

The intact model is meant to reach none of I1, I2, I3, I6, I7 and I8 and to
satisfy L1, each variant to reach its goal, and no file to deadlock. The
cache-leak variant shows why both halves of the design are needed: if a replica
is kept after its scene is cleared and a name is reused, the scene names a
running shell while the cached replica of the dead one is still keyed to the
name, so the Display shows the dead screen and never re-attaches. Ids are never
reused (the `used` guard), and a replica is released when its element leaves the
scene (section 5). The no-deadline variant shows that without `FinishDeadline`
a stalled viewer pins an exited session and its slot forever.

Limits: `DaemonRemove`'s guards (no `ready` replica, no stalled viewer)
abstract "`CLOSE` has been delivered to every viewer"; the daemon cannot see
replica phase, it sees its own bindings. The model has one stalled flag per
session, not one per viewer, and the 30 s grace is a guard, not a clock. The
macOS child reap and the PTY itself are outside the model. Re-run the checks
when the lifecycle code changes.

### Releasing a replica on the shared connection

[`docs/specs/terminal_release.tex`](../specs/terminal_release.tex) models one luxd-pty
connection shared by many replicas, each on its own channel, with the daemon's
frames and attach replies in flight in one ordered stream. Its goals: R1, no
unreleased replica is ever dropped because of a frame for another channel
(`collateral/={}`); R2, no connection error at all (`health=failed`); and
deadlock freedom. The intact model (released-channel memory, cancelled-attach
memory, and a late attach reply that also marks its channel released) reaches
neither goal. Three buggy variants reach both: no
released-channel memory (`terminal_release_channel_buggy.tex`), no
cancelled-attach memory (`terminal_release_attach_buggy.tex`), and a late reply
that closes the channel but does not remember it as released
(`terminal_release_late_reply_buggy.tex`). The daemon queues snapshot data
behind the attach reply, so those frames reach the Display after a late reply
was consumed. Reproduce with `scripts/models/verify_terminal_model.sh`.

[`docs/specs/terminal_reopen.tex`](../specs/terminal_reopen.tex) adds the attach request
queue, the daemon's one-viewer-per-session rule (`ViewerBindings.add`
rejects a second attach of a name on a peer, non-retryably) and the idle
pump. Goals: F, no replica ends stuck `failed` (a reopened
name rejected as a duplicate while a cancelled attach for it is unanswered);
O, no daemon viewer binding survives quiescence (last release with an
unsent attach); C, no collateral disconnect; D, deadlock freedom. The
design the model proves safe closes the connection when the last replica is
released, and holds a reopened name's attach back until the reply to its
cancelled attach is read. Each measure alone fails: closing the idle
connection alone reaches F, deferral alone reaches O, retrying the duplicate
rejection alone reaches O, and the code's design, both measures together, reaches neither.
