# PL-2607: Cloud–okinos Display handoff

**Result:** Both original Hubs followed the Display from Cloud to okinos,
replayed their distinct scenes, and handled only their own clicks. This was
one live run on separate machines, using Lux checkout `f48b5145` on both
hosts. See the [recorded events](./pl-2607-cross-machine-handoff.jsonl).

## Earlier one-VM Display handoff spike

The [earlier spike](https://app.devin.ai/sessions/362093f24d5b45cf8fac1f72f541e8af)
used real Lux mTLS, framing, acknowledgments, replica intake, and
headless D21 dispatch with a prototype registration-based locator. In
[the recorded evidence](./pl-2607-display-locator-replica.json), all six
scenarios passed on loopback and again across isolated Linux network
namespaces on the same VM. The scenarios included distinct ownership of
identical local IDs, click routing, mutation coalescing, Display
replacement, rejection of stale registration, and rejection of an
untrusted TLS peer. From replacement registration to both replicas, the
loopback run measured 203.63 ms; the namespace run measured 247.007 ms
through both acknowledgments. Neither run crossed separate machines.

## Live topology and method

| Host | Local Hub's route to A | Local Hub's route to B |
| --- | --- | --- |
| Cloud | Direct to `127.0.0.1:28430` | `127.0.0.1:28431` → okinos |
| okinos | `127.0.0.1:28431` → Cloud | Direct to `127.0.0.1:28430` |

Each remote route used a loopback socat bridge on TCP 28431, the local
Tailscale HTTP CONNECT proxy on loopback TCP 28432, and peer-private TCP
28430 forwarded by Tailscale Serve to the Display's loopback TCP 28430.
The bridge passed bytes without terminating Lux mTLS. Both nodes were
disposable, independently approved userspace Tailscale instances with
in-memory state, isolated control sockets, and DERP-only transport.
Neither host used a TUN interface, changed host routes or DNS, or enabled
a public listener or Funnel. The daemon's device-bound `%lo` Peer API
socket and the fixed proxy/bridge sockets were loopback-only. A disposable
lab CA signed the leaves from per-host CSRs; the peers did not exchange
private keys.

1. Start Cloud Display A and the two Hubs. The configured locator tries A
   first, then B, and retries while disconnected. Each Hub owns its counter
   scene; the two scenes use identical local frame, scene, and button IDs.
2. A starts empty, installs the two replicas at **10/20** (Cloud/okinos),
   and fires the two replica buttons in order: **11/20**, then **11/21**.
3. Kill A with SIGKILL and keep both Hubs running. After the Hubs detect
   detachment, start fresh Display B on okinos.
4. B starts empty, receives **11/21** from the same Hub identities, and
   fires the replica buttons in order. The counters move to **12/21**,
   then **12/22**. Each Hub logs exactly one handler invocation for its
   button on A and one on B.

## Observed timings

| Event or interval | Time |
| --- | ---: |
| Cloud observed A exited → Cloud Hub detached from A | 16.27 ms |
| Cloud Hub detached from A → attached to B | 32.688 s |
| okinos Hub detached from A → attached to B | 32.750 s |
| B listener setup → both replicas installed | 224.21 ms |
| B Cloud click → changed Cloud replica observed | 60.72 ms |
| B okinos click → changed okinos replica observed | 20.40 ms |

The per-Hub detach-to-attach intervals include the manual wait before
starting B; they are not automatic failover latency. The 224.21 ms is a
measurement on B, not total outage time. Each duration uses a single
machine's monotonic clock. The event rows also retain wall-clock
timestamps for correlation, not cross-host subtraction.

## Scope of the proof

Real Lux code handled the end-to-end mTLS, Hub replication, Display
replica intake, and D21 event routing to the Hub-side handlers. The
configured A/B candidate list, retry policy, process launch and
sequencing, counter scenes, ephemeral PKI setup, and click stimulus were
lab tooling. The click stimulus fired the actual replica element but did
not drive a rendered GUI. This run did not test automatic production
discovery, choosing B while A is still reachable, layout recovery, GUI
rendering or hit-testing, or latency distributions.

The evidence file contains event rows only, with a source role on each
row. It excludes daemon diagnostics, approval data, overlay addresses,
and PKI material.

After the run both hosts stopped the lab roles and bridges, logged out
the ephemeral overlay nodes, and removed local overlay state and
private keys. Local cleanup was checked on both hosts.
