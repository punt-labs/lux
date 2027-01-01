# ADR-0015: Terminal ownership and delivery

- **Status:** ACCEPTED (the owning-Hub route is implemented; cross-Hub
  ordering is a requirement for future work).
- **Builds on:** DES-106, DES-164, DES-166, DES-169, DES-171, DES-173,
  DES-176, and DES-179 in [the decision log](../../DESIGN.md#status-index).
- **Amends:** [ADR-0007](0007-independent-terminal-owner-and-replicas.md)
  and [ADR-0009](0009-terminal-theme.md) where they describe a direct
  Display-to-daemon socket or the retired local relay.
- **Related:** [ADR-0011](0011-terminals-survive-an-upgrade.md) governs
  handover of the daemon itself.

## Context

A Hub can restart or lose its Display connection without ending the
programs running in its terminals. A Display can show terminals from
several Hubs. Neither property requires the Display to connect directly
to the machines' terminal daemons.

## Decision

- **`luxd-pty` owns the shells, terminal state, and scrollback.** The
  daemon creates a session on `new`; `attach` resumes a known session
  without starting a program (DES-106). The Hub stores the scenes that
  name sessions, not the only copy of their terminal state.
- **Terminal traffic goes through the owning Hub.** Each Hub opens a
  separate authenticated terminal stream to the Display over the same
  transport as its scene connection (DES-164, DES-169, DES-179). The Hub
  forwards the stream to its local daemon and back without interpreting
  terminal bytes. This applies to output, snapshots, input and resize;
  there is no direct Display-to-daemon fallback.
- **Process traffic is ordered and reliable; rendering can skip ahead.**
  Deliver terminal traffic in order over a live stream. A Display holds
  a replaceable replica and can advance to a full checkpoint rather than
  replay every intermediate state. On reconnect it reattaches to the
  same session and restores scrollback and output before resuming live
  updates. This is not a promise to buffer or replay user input across
  a broken link: DES-166 discards input while a terminal is unavailable,
  and DES-171 pauses input when part of a line may have been lost.
- **Future cross-Hub delivery must preserve order through partitions.**
  That is a requirement for a future cross-Hub protocol, not an assertion
  that the current terminal route sends bytes between Hubs or that a broker
  has been selected.

## Consequences

A restarted Hub can restore the terminal frame from its owning daemon
without ending the shell. A disconnected frame keeps its place and does
not redirect keystrokes to another terminal (DES-166). DES-173 and DES-176
govern how the Display link is treated when slow or silent; they do not
change shell ownership. A deliberate destructive daemon restart or a daemon
crash is not the same as a Hub restart. ADR-0011 covers preserving daemon
handover where the installed builds support it.

The [terminal routing spike](../architecture/terminal-via-hub-spike.md)
records the measurements and ruling. The
[Hub-restart integration tests](../../tests/pty/test_hub_restart_terminal_live.py)
cover full-checkpoint reattachment and typing across a restart; the
[two-Hub integration tests](../../tests/pty/test_two_hubs_live.py) cover
independent ownership when one Hub restarts.

## Alternatives

- **Display connects straight to the daemon:** adds a second network
  path and trust boundary. Keep it only as a measurement baseline.
- **Hub owns the shells:** a Hub restart would end them.
- **Replay all input after reconnection:** a partial command may already
  have been delivered. Do not guess or replay it.
