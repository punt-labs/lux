# OpenCode conversation isolation and lifetime checks

[The Z model](opencode_sessions.tex) covers private Hub sessions, event
delivery and lifecycle races (PL-2390, PL-2391, PL-2388). Run from the
repository root whenever the plugin's admission or cleanup logic changes:

```sh
scripts/models/verify_opencode_sessions_model.sh
make check-models
```

The first command runs this model alone. The second runs the repository
suite. Set `FUZZ` and `PROBCLI` to absolute executable paths if needed.
Each process has a 120-second limit (`MODEL_TIMEOUT`) and five seconds to
exit on termination. Install GNU `timeout` or `gtimeout`. Each run prints
its unique log directory under `.tmp/` or `MODEL_OUTPUT_DIR`.

## Bounds and results

ProB 1.15.1, December 2026: both checks visited every reachable state and
covered every operation. No safety violation or deadlock was found.

| Projection | Operations | States | Transitions in deadlock run | Mutants caught |
| --- | ---: | ---: | ---: | ---: |
| Conversation registry | 10 | 2,848 | 28,219 | 5 |
| Settings, lease and paired transports | 15 | 231 | 730 | 7 |

`fuzz -t` accepted the complete source, both projections and all 12 mutants.
The script extracts each marked section with a single `Init` for ProB.
It requires exhaustive safety checks and a goal trace for every expected
failure or positive example. The focused run took 117 seconds on Linux.

`oldA` and `nextA` represent successive generations of A. `peer` is B,
including a fork sharing A's checkout. The model allows one replacement,
one outstanding permission decision per generation, and one queued event.
It groups concurrent pending calls by generation. A set represents one
opening promise per generation; `joined` records a second caller waiting
on it. These bounds allow a late callback to overlap a replacement and B.

The second projection follows A through one external disable and re-enable.
`prior` and `fresh` identify the two settings generations, even before the
first transport opens. `FirstGrant` combines grant and HTTP open. `Pair`
adds a WebSocket for the same owner. The Hub lease can expire independently
of either connection. `Age` advances to the renewal window, and `Expire`
represents a sweep. Each generation has at most one heartbeat in flight.
The two runs check different interleavings separately. They do not explore
the full product of B's calls, A's outstanding open and lease timers.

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
| First permission during external settings changes | `pending-restored` reaches a fresh HTTP owner with the prior decision pending. `RejectOld` can drain it. `lifecycle-safety` rejects any prior HTTP owner after re-enable. |
| Delayed disabled status | `ReadOff` captures the prior owner. `ApplyOff` removes only that owner. `delayed-off` reaches delivery on a fresh pair while the old snapshot is outstanding. |
| Lease renewal and expiry | `lapsed` reaches an expired lease with both connections open and a heartbeat outstanding. `Renew` resets only a current lease. `DropExpired` discards both connections. |
| Paired delivery | `heartbeat-delivery` reaches renewal and MCP delivery in the fresh generation. The WebSocket must match HTTP ownership. The leased inbox retains the writer, and expiry clears pending events. |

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
- **Stale first permission:** RequestFirst(prior), ExternalOff, EnableAgain,
  FirstGrant(prior). Checking only whether the plugin is enabled admits A's
  old permission before A ever had a transport.
- **Delayed status:** RequestFirst(prior), FirstGrant(prior), ExternalOff,
  ReadOff, EnableAgain, RequestFirst(fresh), FirstGrant(fresh),
  ApplyOff({fresh}). Looking up A again removes its replacement.
- **Mismatched pair:** ExternalOff, EnableAgain, RequestFirst(fresh),
  FirstGrant(fresh), Pair(fresh). The mutant binds the prior WebSocket.

The last four traces start with RequestFirst(prior), FirstGrant(prior),
Pair(prior):

- **Late renewal:** Age, Heartbeat(prior), Expire, Renew(prior). The
  transport reports renewal after the Hub has dropped the lease.
- **Unchanged deadline:** Age, Heartbeat(prior), Renew(prior). The renewed
  lease remains eligible for immediate expiry.
- **Orphan event:** Age, Publish(waiting), Expire. The inbox retains an
  event after its lease expires.
- **WebSocket takes the writer:** Publish(diverted). Pairing replaced the
  MCP writer, so the event went to the WebSocket instead of the inbox.

These are model results. Plugin tests must independently exercise real
session and checkout validation, count actual opens, check abort signals,
observe MCP termination and verify event routing through the Hub. The
model assumes callbacks can resolve and makes no timing or fairness claim.
