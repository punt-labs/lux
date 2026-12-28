# ADR-0007: Independent terminal owner; Display holds replaceable replicas

- **Status:** PARTLY SUPERSEDED by
  [ADR-0008](0008-machine-enabled-terminal-menu-launcher.md) (the owner's
  start policy). The rest is SHIPPED. Under ADR-0008 the daemon is a
  supervised service, and nothing starts it implicitly. How sessions are
  created, identified and removed is DES-106. The direct Display-to-owner
  connection described below is also superseded: the operator ruled that
  terminal bytes go through the Hub
  ([spike](../architecture/terminal-via-hub-spike.md#ruling)), and since PL-2662
  and PL-2663 the Display connects to a byte-pipe relay in the local Hub, which
  forwards to `luxd-pty`. Ownership, attach and flow control are unchanged.
- **Date:** 2026-11-18
- **Evidence:** `docs/pty_{attach,child,peer,credit,daemon}.tex` and their
  coverage reports; `src/punt_lux/pty/`, `src/punt_lux/terminal/`;
  `tests/pty/` and `tests/wire/stream/`.

## Context

A shell must survive Display restart, crash and upgrade. Display ownership
cannot satisfy that goal. Owning PTYs in the Hub would merely move the
failure boundary to Hub restart. The Display
reads terminal bytes straight from the owner over a local socket; the Hub
carries the scene that names the session, not the stream.

The scope is local terminal lifetime separation, not a merger of Lux, Vox or
biff, a distributed blackboard, a remote transport or an agent API.

## Decision

### Owner and replicas

- One local `luxd-pty` per endpoint owns PTY masters, program process groups and
  authoritative Ghostty terminals. The default endpoint is per user. Explicit
  short socket paths permit isolated test instances, not multiple owners of
  the same endpoint.
- The Display attaches directly to `luxd-pty` over its Unix socket
  (`display/terminal/remote_pool.py`, `terminal/connection.py`). It owns
  replaceable native screen replicas and render/input resources, never the
  programs. The Hub stores and replicates the element that names the session;
  it does not carry terminal bytes or input.
- The daemon parses output even with no viewers. Only the authoritative parser
  answers automatic program queries; replicas do not duplicate those replies.
- Only a `new` request creates a session, and its id has the form
  `t<boot>.<n>` (DES-106). `attach` resumes a running session and never starts
  a program, so repainting an element or reconnecting a Display cannot respawn
  a shell.
- When a program exits, every viewer is sent CLOSE and the session is removed
  (`session_roster.py`); a finished session whose viewer never acknowledges is
  abandoned after a grace period.
- Viewer close/detach and scene removal do not imply kill. Explicit session kill
  or daemon shutdown terminates held processes with bounded cleanup/reaping.
  A daemon crash ends its sessions. An upgrade hands them to the new code
  (ADR-0011).

### Attach and flow

- Normal attach requires matching wire generation and Ghostty snapshot version.
  The wire generation is `WIRE_VERSION` in
  `wire/stream/control.py`; failure replies identify retryable
  operation faults separately from permanently invalid requests. A binary native snapshot carries both
  screens, bounded history and parser continuation. Its cut precedes all live
  tail bytes sent to that viewer.
- Continuation tracking is enabled before parsing and bounded at 64 KiB. When
  a checkpoint is unavailable, live lag repaint waits/retries. An unavailable
  initial attach closes that viewer connection so the Display's bounded
  reconnect path can retry after parser ground, rather than remaining FAILED.
  Programs and other peers are not terminated. Persistent snapshot size/resource
  failures still need product-level diagnostics/limits.
- VT paint remains an explicit visible-state fallback utility, not a lossless
  checkpoint or a negotiated wire-version downgrade. Version mismatches fail.
- Every viewer has an independent 256 KiB credit window, including snapshot
  fragments. ACKs return only outstanding debt. Receivers acknowledge retained
  fragments before whole-snapshot adoption, permitting transfers larger than
  a window without deadlock.
- Unsent tail is bounded at 4 MiB. Overflow drops only unsent backlog and
  requests a fresh snapshot. Old in-flight debt survives reset. An unfinished
  initial snapshot is not restarted by every output burst. SNAPSHOT_START
  marks repaint/resize replacement metadata.
- Multiple viewers share one process. The last viewer to type or request a
  resize sets the grid; all viewers receive authoritative size/snapshot state.
  Passive geometry preserves its desired grid and does not fight the active
  viewer on every render. This is not collaboration arbitration/ACL policy.
- Framing caps payloads at 1 MiB and socket reads at 64 KiB. Display socket
  pumps are byte/time bounded. A socket send coalesces at most 64 KiB of ordered
  frames, preserving partial-send tails and avoiding one tiny ACK per pump.

### Start and lifecycle

- The owner is a supervised service (ADR-0008). Nothing starts it implicitly:
  the Display neither starts it nor kills it on close.
- A nonblocking lifetime flock precedes stale cleanup, bind and listen. It is
  retained through endpoint/session cleanup; the kernel releases it on crash.
  The reusable lock inode is never unlinked, avoiding old/new-inode split locks.
- Private directory/lock/log/socket validation and kernel same-UID credentials
  establish the local boundary. Stale cleanup removes only an owned refused
  socket with unchanged device/inode. Live listeners, symlinks and non-socket
  nodes are not silently removed. Other connection errors do not authorize unlink.
- The supervised service runs until stopped. A headless owner started with
  `--no-menu` exits after a continuous 30-second interval with no clients
  **and no sessions**; exited sessions are removed, so they never hold it up.
  The socket is transient; private reusable lock/log files intentionally remain
  (inode-safe runtime state, not a zero-file cleanup).
- Programs get HOME/USER/LOGNAME/SHELL from the user database and exclude
  Display-only runtime variables. An isolated Display HOME does not become a
  shell's login home.

### Security and resource scope

Same UID is shell authority. It is not an agent capability,
consent check, per-room authorization, signed remote protocol or sandbox.
A `new` request starts a program, so who may send one is a security
question; do not infer consent merely from the daemon socket's UID check.

The service caps sessions/peers and wire buffers. Native history is 10,000
lines and encoded snapshots are capped at 16 MiB. These bounds are not a
complete per-user memory budget, soak proof or log-rotation policy.

## Consequences

- A shell survives Display restart and SIGKILL: a restarted Display attaches by
  id and receives a snapshot of the screen, bounded history and parser state.
- A native snapshot attach is one local socket round trip once the connection
  is up; the first attach also waits out the pool's retry interval.
- Bounded wire batching keeps input latency low during output floods, but input
  during a flood is slower than quiet input. The daemon's throughput ceiling is
  not established.
- Formal models check bounded attach, child ownership, peer authorization,
  credit/reset and claim/idle safety; deliberate mutations find violations.
  They do not prove native fidelity, scheduler fairness, OS behavior or absence
  of leaks over an unbounded run. Coverage reports state those gaps.

## Alternatives considered

- **Keep the program in Display:** cannot survive its crash; rejected.
- **Move it into Hub:** couples program lifetime to Hub and expands scope;
  rejected.
- **Route bytes through Hub:** would add a hop to every keystroke and frame;
  the Display connects directly instead.
- **Unbounded output queues or dropping bytes without reset:** memory growth or
  invalid replica state; rejected in favor of credit and authoritative repaint.
- **ANSI repaint as complete persistence:** loses history/continuation and other
  native state; rejected as the normal matching-version attach path.
- **Rust daemon first:** no evidence requires the rewrite. Python orchestration
  plus native Ghostty remains the implementation.
