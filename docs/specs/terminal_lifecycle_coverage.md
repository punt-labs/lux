# Terminal lifecycle: held sessions, checks and test partitions

Model: [`terminal_lifecycle.tex`](terminal_lifecycle.tex). Design:
[`terminal-launchers.md`](../architecture/terminal-launchers.md), DES-139.

## Verification status

**The specification is unproven.** The three models that carry `held` pass `fuzz`. `z-spec model-check` on the main
model passes at set size 2: 356534 states, 3033164 transitions. `DropReplica`
never fires, because scene removal releases replicas in the same step. That run
checks deadlock and the state types only. None of the goals below has been
checked: each is a claim the model is built to test, not a result.

The model does not cover a session that never started: its directory cannot be
entered, or its shell cannot be run. The daemon holds such a session even when
it has no command; the model never holds one without. Nor does it model a
program that ends while a child of it still holds the terminal.

## Commands

Each goal must be unreachable in `terminal_lifecycle.tex`.

```text
probcli docs/specs/terminal_lifecycle.tex -model_check -nodead -p DEFAULT_SETSIZE 2 -goal '<predicate>'
```

| Id | Predicate |
|---|---|
| I1 | `#n.(n:dom(scene) & sync=synced & not(n:dom(daemon) & daemon(n)=scene(n) & dstate(n)/=exited) & (n\|->scene(n)) /: endedEv)` |
| I6 | `#n.(n:dom(scene) & n:dom(daemon) & daemon(n)=scene(n) & dstate(n)/=exited & #s.(s:SHELL & (n\|->s):dom(replica) & s/=scene(n)))` |
| I7 | `sync=synced & createdEv={} & endedEv={} & #n.(n:dom(daemon) & dstate(n)/=exited & not(n:dom(scene) & scene(n)=daemon(n)))` |
| I2, I3, I8 | as in `scripts/verify_terminal_model.sh` |
| H1 | `#n.(n:dom(daemon) & dstate(n)=held & (n /: launched or outcome(n)=stInterrupt or outcome(n)=stClean))` |
| H2 | `dom(tag)/=dom(daemon) or card(daemon)>maxSessions or #(a,b).(a:dom(tag) & b:dom(tag) & a/=b & tag(a)=tag(b))` |
| H3 | `stranded/={}` |
| H4 | `#n.(n:toldClose & n:dom(daemon) & dstate(n)/=exited)` |
| H5 | `#n.(n:dom(daemon) & dstate(n)=held & (n\|->daemon(n)):dom(replica) & replica(n\|->daemon(n))=gone)` |

Deadlock: the same command without `-nodead` and `-goal`.

The way out, checked with `-ctlformula` for `NAME1` and `NAME2`:
`AG({NAME1:dom(daemon) & dstate(NAME1)=held} => EF({NAME1:closedByUser}))`.

These goals must be **reachable**, or the checks above prove nothing:

| Id | Predicate |
|---|---|
| held exists | `#n.(n:dom(daemon) & dstate(n)=held)` |
| held with a stalled viewer | `#n.(n:dom(daemon) & dstate(n)=held & n:stalled)` |
| slot taken again after a close | `maxSessions=1 & closedByUser/={} & daemon/={}` |

Fidelity goals, each of which must be reachable:

| Variant | Goal |
|---|---|
| `terminal_lifecycle_held_reconcile_buggy.tex` | H3 |
| `terminal_lifecycle_early_sweep_buggy.tex` | `#n.(n:toldClose & n:dom(daemon) & dstate(n)=held)` |

## Test partitions for the implementation

### When a session is held

| Session | Ending | Held |
|---|---|---|
| launcher | non-zero status, early or late | yes |
| launcher | status 0 within 5 s | yes |
| launcher | status 0 after 5 s | no |
| launcher | SIGINT, or status 130, within 5 s | no |
| launcher | alive 1 s after closing its terminal | yes |
| shell, including a launcher entry with an empty command | any of the above | no |

Also: exactly 5 s; PTY closes before the status is known; status known before
the PTY closes; no signal is sent to the group before the status is read.

### Between the PTY closing and the status

- `list` reports the session as live, so reconcile keeps and opens its window.
- A Display attaching is accepted.
- No `CLOSE`, no `ended` event.
- `kill` removes it.

### While held

- No `CLOSE`, no `ended` event, after sweeps past 30 s, with and without a viewer
  that has stopped taking output.
- `list` reports `held`; reconcile keeps the window and opens a missing one.
- Watch loss, then reconnect; helper restart; Hub restart: the window returns.
- A restarted Display attaches and receives the screen with the status line.
- Resize changes the parser grid after the PTY is closed, and the session stays
  held. Input is dropped.
- The label is taken (`claude (2)` for the next), and it counts toward 16.
- × (`kill`) removes the session and window, frees label and slot, and leaves no
  process. `kill` while the watch is lost: reconcile closes the window.
- A repeated retry token returns the held session and starts nothing.
- Daemon shutdown removes it.
