# Docs Guide

Use this file to find the right document for a question, or when the repo's
documentation seems to disagree with itself. It lists every kind of document
under `docs/`, grouped by purpose. The Z specifications are listed by model;
each model's fidelity variants (files ending `_buggy.tex`) sit beside it and
are not listed one by one.

These kinds of document answer different questions:

- the target architecture: where the rewrite is heading
- the current architecture: what the code does today
- guides and reference: how to use Lux
- decision records: why a choice was made
- formal models: Z specifications checked with ProB, each with a coverage
  audit that maps its test partitions to tests
- research and concepts: background and alternatives, not plans

## Start Here

- [architecture/target/target.md](./architecture/target/target.md) — the
  canonical target architecture. On any design conflict, it wins.
- [architecture/system.tex](./architecture/system.tex) →
  [system.pdf](./architecture/system.pdf) — the current architecture,
  including the identity ladder, multi-Hub aggregation, and the cross-host
  transport and trust design (DES-089, DES-090).

For "what are we building toward?", read the target documents. For "what does
the code do today?", read `system.tex`.

## Users and Integrators

- [user-guide.md](./user-guide.md) — how Lux works and how to use it: asking
  the agent, the Projects menu, scenes and frames, applets, turning Lux on for a
  repository, terminals, and what to do when something looks wrong.
- [reference.md](./reference.md) — every command, slash command, MCP tool, and
  element kind, for lookup.
- [library.md](./library.md) — the Python library guide: `LuxClient`, the
  persistent `LuxHubClient` listener, and connecting to `luxd`'s MCP endpoint
  directly. The [README](../README.md) is for users; this is the developer
  companion.
- [api-reference/index.md](./api-reference/index.md) — the generated Python
  API reference for the client and its accessors.
- [service-lifecycle.md](./service-lifecycle.md) — restart readiness checks,
  launchd recovery, and terminal service wiring, for people working on the
  services.
- [workspace.md](./workspace.md) — the published workspace: its three
  distributions, how they build, and how their versions are released.
- [../PRIVACY.md](../PRIVACY.md) — what Lux records in its telemetry and log.

## Development Process and Standards

- [WORKFLOW.md](./WORKFLOW.md) — the three nested loops (backlog, PR, mission)
  every change in this repository runs through.
- [demo-stack.md](./demo-stack.md) — `make demo-stack`: an isolated Hub and
  Display on a virtual X screen where an agent clicks, for the demo gate.
- [standards/python-oo.md](./standards/python-oo.md) — the repo-level
  implementation standard: Lux's OO-only policy and the ratchet that enforces
  it. It is not an architecture document.

## Target Architecture

- [architecture/target/README.md](./architecture/target/README.md)
- [architecture/target/target.md](./architecture/target/target.md)
- [architecture/target/topology.md](./architecture/target/topology.md)
- [architecture/target/ui-model.md](./architecture/target/ui-model.md)
- [architecture/target/element-contract.md](./architecture/target/element-contract.md)
- [architecture/target/introspection-api.md](./architecture/target/introspection-api.md)

These describe the intended Hub-authoritative architecture: the Hub owns the
scenes, the Display holds a replica, and interactions route back to the Hub.

## Current Architecture and Design Notes

- [architecture/system.tex](./architecture/system.tex) — the current system
  view (see Start Here).
- [architecture/terminal-lifecycle.md](./architecture/terminal-lifecycle.md) —
  the terminal session lifecycle, namespace and menu, with the terminal
  daemon unit it describes. Its formal model is `terminal_lifecycle.tex`
  below.
- [architecture/display-server.tex](./architecture/display-server.tex) →
  [pdf](./architecture/display-server.pdf) and
  [architecture/workspace-model.tex](./architecture/workspace-model.tex) →
  [pdf](./architecture/workspace-model.pdf) — Z models of the single-process
  display server (frame handling) and the workspace (frames, client identity,
  world menu, frame aggregation). The Hub/Display split came after them, so
  they are not the main architecture narrative; their refinement tests still
  hold the Display code to them.
- [architecture/navigation-mockup.html](./architecture/navigation-mockup.html)
  — a mockup of three ways to find a window in the terminal menus.
- [architecture/workspace-extraction.json](./architecture/workspace-extraction.json)
  — the module and import-edge counts recorded for the split of the service
  and client packages out of the root package.

## Decision Records

- [../DESIGN.md](../DESIGN.md) — the log of settled decisions (`DES-NNN`),
  appended in order. Consult it before proposing a design.
- [adr/README.md](./adr/README.md) — decision records for the terminal:
  engine, Python binding, bulk row decode, input encoders, cell geometry, the
  independent terminal owner and replicas, and the machine-enabled terminal
  menu launcher. Files `0001` to `0005`, `0007` and `0008`.
- [terminal-known-limitations.md](./terminal-known-limitations.md) — what the
  terminal does not yet do.

## Formal Specifications

Each model is a Z specification, type-checked with `fuzz` and model-checked
with ProB. `make check-models` runs the checks that have a script. Re-run the
type check and model check whenever the modeled code changes. A fidelity
variant beside a model reproduces the defect the design closes; a model that
cannot reproduce its defect is too abstract to trust.

### Display and Hub lifecycle

| Model | Coverage audit | What it proves |
|---|---|---|
| [display_lifecycle.tex](./display_lifecycle.tex) → [pdf](./display_lifecycle.pdf) | [display_lifecycle_coverage.md](./display_lifecycle_coverage.md) | The Display singleton's spawn, reap and bind lifecycle: it serves, never unlinks a live socket, has no two winners, and cannot deadlock |
| [display_restart_readiness.tex](./display_restart_readiness.tex) | [display_restart_readiness_coverage.md](./display_restart_readiness_coverage.md) | The restart readiness observer: success is reported only after a replacement listener is seen |
| [display_linkage.tex](./display_linkage.tex) → [pdf](./display_linkage.pdf) | [display_linkage_coverage.md](./display_linkage_coverage.md) | Demand-driven presence: the Hub never spawns the Display, only dials, holds content and retries; the four-way link classification; the disconnected retry's own backoff curve |
| [display_crash_loop.tex](./display_crash_loop.tex) | — | Crash-respawn quarantine (DES-085): a scene that keeps crashing the Display is quarantined |
| [crash_attribution.tex](./crash_attribution.tex) | [crash_attribution_coverage.md](./crash_attribution_coverage.md) | Which scenes the Hub charges when the Display dies: charged once, from the dead connection's own acknowledgement ledger, and never for a Hub-ended connection. [crash_attribution_inflight_ack_drain.tex](./crash_attribution_inflight_ack_drain.tex) refines the in-flight acknowledgement |
| [hub_replicator.tex](./hub_replicator.tex) → [pdf](./hub_replicator.pdf) | [hub_replicator_coverage.md](./hub_replicator_coverage.md) | Hub-to-Display replication: coalescing, torn-read exclusion, send-failure recovery, menu re-mark |
| [peripheral_registry_lifecycle.tex](./peripheral_registry_lifecycle.tex) | — | The Hub's peripheral registry: static endpoint and worker composition |
| [hub_display_reconciliation.tex](./hub_display_reconciliation.tex) | [hub_display_reconciliation_coverage.md](./hub_display_reconciliation_coverage.md) | Manifest reconciliation and single-owner preemption (DES-068); the name-keyed clause is superseded by `crosshost_hubid_preemption.tex` |
| [reconciliation_hub_reject.tex](./reconciliation_hub_reject.tex) → [pdf](./reconciliation_hub_reject.pdf) | — | A Hub that rejects a reconciliation commit: the Display converges to the Hub's value |
| [scene_id_namespacing.tex](./scene_id_namespacing.tex) → [pdf](./scene_id_namespacing.pdf) | — | Connection-scoped store keys: no collisions, idempotency, malformed ids rejected (DES-086) |
| [patch_application.tex](./patch_application.tex) → [pdf](./patch_application.pdf) | — | No agent patch can terminate the Display; rejected patches are atomic |
| [patch_atomicity.tex](./patch_atomicity.tex) → [pdf](./patch_atomicity.pdf) | — | Table patch rollback: a failed patch leaves no partial state |

### Connections, listeners and menus

| Model | Coverage audit | What it proves |
|---|---|---|
| [listen_lifecycle.tex](./listen_lifecycle.tex) → [pdf](./listen_lifecycle.pdf) | [listen_lifecycle_coverage.md](./listen_lifecycle_coverage.md) | WebSocket listen-leg ownership and callback-registration atomicity across same-identity reconnects |
| [listener_lifecycle.tex](./listener_lifecycle.tex) | [listener_lifecycle_coverage.md](./listener_lifecycle_coverage.md) | The Hub-to-Display listener: per-dial socket, reader-slot and reply-sink ownership, stale-reader isolation, reply matching and retirement |
| [listener_locks.tex](./listener_locks.tex) | [listener_lifecycle_coverage.md](./listener_lifecycle_coverage.md) | Deadlock-freedom and acquisition order for the request, reader-slot, generation, socket and queue locks |
| [dial_settlement.tex](./dial_settlement.tex) | [dial_settlement_coverage.md](./dial_settlement_coverage.md) | How a dial is ended and settled: the holder of the reader slot settles, everyone else asks, and an asker refused behind a held slot waits a bounded time |
| [connection_lease_reaping.tex](./connection_lease_reaping.tex) → [pdf](./connection_lease_reaping.pdf) | [connection_lease_reaping_coverage.md](./connection_lease_reaping_coverage.md) | Client-registry lease reaping: the separate departure paths and the background backstop, with reconnect and reap excluding each other |
| [crosshost_connection_lifecycle.tex](./crosshost_connection_lifecycle.tex) | [crosshost_transport_coverage.md](./crosshost_transport_coverage.md) | Cross-host transport (DES-090): no content before verification, across the TLS handshake and the hub-id cross-check |
| [crosshost_hubid_preemption.tex](./crosshost_hubid_preemption.tex) | [crosshost_transport_coverage.md](./crosshost_transport_coverage.md) | Cross-host transport (DES-090): at most one live connection per Hub id, for many concurrently reconnecting Hubs |
| [client_calls.tex](./client_calls.tex) | [client_calls_coverage.md](./client_calls_coverage.md) | The Hub's typed request to a provider client and its reply (DES-107): the registration map, the pending-call table and the five outcomes of a call |
| [client_calls_locks.tex](./client_calls_locks.tex) | [client_calls_coverage.md](./client_calls_coverage.md) | The request relay's lock order is deadlock-free |
| [menu_lifecycle.tex](./menu_lifecycle.tex) | [menu_lifecycle_coverage.md](./menu_lifecycle_coverage.md) | Agent-menu ownership, inbox delivery and session departure (DES-098): no false-positive delivery, and menu-ownership integrity |
| [menu_lifecycle_delivery.tex](./menu_lifecycle_delivery.tex) | [menu_lifecycle_coverage.md](./menu_lifecycle_coverage.md) | Refines the lifecycle model with the fate of an enqueued but undrained menu event across a departure |
| [menu_lifecycle_bounded_inbox.tex](./menu_lifecycle_bounded_inbox.tex) | [menu_lifecycle_bounded_inbox_coverage.md](./menu_lifecycle_bounded_inbox_coverage.md) | The per-connection inbox bound: no overshoot past the cap, and drops are minimal |
| [menu_presence.tex](./menu_presence.tex) | [menu_presence_coverage.md](./menu_presence_coverage.md) | Which sessions earn a Projects-menu entry, and what every change to that set owes the Hub |
| [menu_presence_locks.tex](./menu_presence_locks.tex) | [menu_presence_coverage.md](./menu_presence_coverage.md) | The lock order of the menu-presence operations is deadlock-free |
| [writer_publish_generation.tex](./writer_publish_generation.tex) | — | Session-writer publish atomicity: no cross-generation put, so no message lands in a detached queue or a later session of the same connection id |
| [applet_session_claim.tex](./applet_session_claim.tex) | [applet_session_claim_coverage.md](./applet_session_claim_coverage.md) | Two applet starts for one session: only the holder of the kernel lock serves, and exit releases it |

### Frames, tabs and the board

| Model | Coverage audit | What it proves |
|---|---|---|
| [frame-visibility-lifecycle.tex](./frame-visibility-lifecycle.tex) | [frame_visibility_lifecycle_coverage.md](./frame_visibility_lifecycle_coverage.md) | Frame lifecycle (DES-065, DES-088, DES-103): two visibilities; content pushes never write visibility, focus or tab; the close button needs an end handler. Run by `make check-models` |
| [frame_expiry.tex](./frame_expiry.tex) | [frame_expiry_coverage.md](./frame_expiry_coverage.md) | Frame TTL expiry: a frame with a future deadline is always shown, and every removal path disarms it |
| [frame_info_popup.tex](./frame_info_popup.tex) | [frame_info_popup_coverage.md](./frame_info_popup_coverage.md) | The frame-info glyph and its popup: press, hold, drag and release against ImGui's own dismissals, and frames that appear and vanish meanwhile |
| [tab_bar_selection.tex](./tab_bar_selection.tex) → [pdf](./tab_bar_selection.pdf) | — | The tab-bar selection state machine |
| [header_toggle_reconciliation.tex](./header_toggle_reconciliation.tex) | — | A collapsing header's open state across the click-to-re-push window: one click moves the rendered state once, and the Hub wins once it has spoken |
| [commit_on_idle_reconciliation.tex](./commit_on_idle_reconciliation.tex) → [pdf](./commit_on_idle_reconciliation.pdf) | — | Commit-on-idle reconciliation for continuously edited, non-atomic inputs |
| [board_ordering.tex](./board_ordering.tex) | [board_ordering_coverage.md](./board_ordering_coverage.md) | The beads board's ordering: neither the slot nor the Display goes backwards, and the Display never shows a board the slot refused |

### Terminals

| Model | Coverage audit | What it proves |
|---|---|---|
| [terminal_lifecycle.tex](./terminal_lifecycle.tex) | — | Terminal session lifecycle across the terminal daemon, the helper that owns the Hub scenes and frames, and the Display's replicas. Described in `architecture/terminal-lifecycle.md` |
| [terminal_release.tex](./terminal_release.tex) | — | Replicas multiplexed over one daemon connection, each on its own channel: a replica released while frames or an attach reply are in flight |
| [terminal_reopen.tex](./terminal_reopen.tex) | — | Releasing and reopening replicas: the attach request queue, the one-viewer-per-session rule and the idle pump |
| [pty_attach.tex](./pty_attach.tex) → [pdf](./pty_attach.pdf) | [pty_attach_coverage.md](./pty_attach_coverage.md) | Attach: snapshot cut, ordered tail and detach, with several viewers on one terminal |
| [pty_child.tex](./pty_child.tex) → [pdf](./pty_child.pdf) | [pty_child_coverage.md](./pty_child_coverage.md) | Child ownership: the child is reaped before it is forgotten, so no signal reaches a reused process id |
| [pty_credit.tex](./pty_credit.tex) → [pdf](./pty_credit.pdf) | [pty_credit_coverage.md](./pty_credit_coverage.md) | Viewer credit and lag repaint: independent windows, and a repaint that never replaces an incomplete snapshot forever |
| [pty_daemon.tex](./pty_daemon.tex) → [pdf](./pty_daemon.pdf) | [pty_daemon_coverage.md](./pty_daemon_coverage.md) | The terminal daemon's lifetime claim and idle shutdown only when it has no clients and no sessions |
| [pty_peer.tex](./pty_peer.tex) → [pdf](./pty_peer.pdf) | [pty_peer_coverage.md](./pty_peer_coverage.md) | Authenticated, version-negotiated peers: the user-id check precedes registration, and closing a peer keeps its programs |
| [pty_restart.tex](./pty_restart.tex) | — | Restart readiness: success is reported only after a replacement listener is observed |
| [new_tokens.tex](./new_tokens.tex) | [new_tokens_coverage.md](./new_tokens_coverage.md) | The terminal daemon's memory of retry tokens: the entry it keeps for each launch admitted from a `new` request's token (DES-107) |

## Research and Concepts

- [imgui/primitive-catalog.md](./imgui/primitive-catalog.md) — a Dear ImGui and
  ImPlot widget and primitive reference, researched on a fixed date (see its
  header). It does not track new ImGui releases and is independent of Lux's
  architecture.
- [concepts/](./concepts/) — alternative concepts. None is an approved plan or
  under active development, and none guides implementation:
  - [concepts/pharo-inspiration.md](./concepts/pharo-inspiration.md) — a
    Pharo-centered display server.
  - [concepts/self-extending-display.md](./concepts/self-extending-display.md)
    — a display server that extends itself.
  - [concepts/extension-architecture.tex](./concepts/extension-architecture.tex)
    → [pdf](./concepts/extension-architecture.pdf) — an extension architecture
    for the display.
  - [concepts/vox-rooms/README.md](./concepts/vox-rooms/README.md) — Vox Rooms,
    a product concept at brainstorm stage, with its PR/FAQ, review notes,
    mockups and prototype.
- [assets/](./assets/) — screenshots used by the README and guides.
