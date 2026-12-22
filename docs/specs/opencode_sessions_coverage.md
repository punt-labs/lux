# OpenCode conversation isolation and lifetime checks

[The Z model](opencode_sessions.tex) covers private Hub sessions, event
delivery and lifecycle races (PL-2390, PL-2391, PL-2388). Run from the
repository root whenever the plugin's admission or cleanup logic changes:

```sh
scripts/verify_opencode_sessions_model.sh
make check-models
```

The first command runs this model alone. The second runs the repository
suite. Set `FUZZ` and `PROBCLI` to absolute executable paths if needed.
Each process has a 120-second limit (`MODEL_TIMEOUT`) and five seconds to
exit on termination. Install GNU `timeout` or `gtimeout`. Each run prints
its unique log directory under `.tmp/` or `MODEL_OUTPUT_DIR`.

## Bounds and results

ProB 1.15.1, December 2026: **2,848 states and 28,219 transitions** in the
deadlock run. ProB exercised all ten operations. Isolation and lifetime
each exhausted 2,848 states with zero errors. `fuzz -t` accepted the model
and all five mutants. The harness requires exhaustive completion for each
safety check and a goal trace for every expected failure or positive example.

`oldA` and `nextA` represent successive generations of A. `peer` is B,
including a fork sharing A's checkout. The model allows one replacement,
one outstanding permission decision per generation, and one queued event.
It groups concurrent pending calls by generation. A set represents one
opening promise per generation; `joined` records a second caller waiting
on it. These bounds allow a late callback to overlap a replacement and B.

## Partitions and executable checks

| Partition | Operations and checks |
| --- | --- |
| Missing session, invalid checkout, refusal | `Ask` needs a current session. `Deny` discards a failed decision without opening. `permission-fidelity` exercises a grant after invalidation. |
| First use, concurrent use, reuse | `Grant` starts an open only on a miss. `coalesced` reaches a join while B is live. `Complete` releases pending calls while keeping the binding. |
| Independent queues | `QueueA` addresses the transport. `Receive` uses the reader's transport. `delivered` reaches A with B live. `isolation` rejects B or a replacement receiving A's event, aliased routes and orphan queues. |
| Move or reconnect | `Invalidate` retires A and admits a fresh generation. `replacement` reaches a live replacement during old cleanup. |
| Archive, delete, disable, shutdown | `Invalidate` retires one owner for archive/delete and all owners for disable/shutdown. `lifetime` rejects stale calls, joined calls without an open, and stale live entries. |
| Late open, termination | `Opened` sends retired results to `closing`. `lifetime` requires connected transports to equal live plus closing. `Terminated` removes only the retired ticket. |
| Quiescence | `deadlock` checks progress with deadlock detection enabled. `Stopped` permits a self-loop only after all owners and callbacks drain. |

## Observed counterexamples

Each mutant edits one rule in a temporary copy. The following traces omit
initialization. A denotes `oldA`, A2 denotes `nextA`, and B denotes `peer`.
The full traces are in `*-fidelity.log`.

- **Shared transport:** Ask(A), Ask(B), Grant(A), Opened(A), QueueA,
  Grant(B), Opened(B), Receive(B). B consumes A's event.
- **Late permission:** Ask(A), disable, Grant(A). A retired call becomes busy.
- **Late open:** Ask(A), Grant(A), shutdown, Opened(A). A becomes live again.
- **Stale cleanup:** Ask(A), Grant(A), move, Ask(A2), Opened(A), Grant(A2),
  Opened(A2), Terminated(A). A2 loses its binding with a call pending.
- **Missing termination:** Ask(A), Grant(A), Opened(A), shutdown. A remains
  connected outside both the live registry and the closing set.

These are model results. Plugin tests must independently exercise real
session and checkout validation, count actual opens, check abort signals,
observe MCP termination and verify event routing through the Hub. The
model assumes callbacks can resolve and makes no timing or fairness claim.
