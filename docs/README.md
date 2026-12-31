# Docs Guide

Every document in the repository, grouped by class. Use it to find the right
document for a question, or when two documents seem to disagree.

On any design conflict,
[architecture/target/target.md](./architecture/target/target.md) wins. For
what the code does today, read
[architecture/system.tex](./architecture/system.tex). Settled decisions are in
[DESIGN.md](../DESIGN.md).

## Guides for users

- [../README.md](../README.md) — what Lux is, how to install it, and a tour of
  the window.
- [user-guide.md](./user-guide.md) — how to use Lux: asking the agent, the
  Projects menu, scenes and frames, applets, terminals, and troubleshooting.
- [One-Host Setup](./setup-one-host.md) — use the published installer, set
  up an agent, and open a terminal on the same computer.
- [LAN With SSH](./setup-lan-ssh.md) — use the published SSH socket tunnel
  or try direct enrollment from matching source builds.
- [Tailscale With SSH or Console](./setup-tailscale.md) — enroll a remote
  Hub from an unreleased build over a private network.
- [Remote Display Reference](./guide-remote-display.md) — transport details
  and troubleshooting for SSH socket tunnels and direct links.
- [../PRIVACY.md](../PRIVACY.md) — what Lux records in its telemetry and log.

## Guides for contributors

- [../CONTRIBUTING.md](../CONTRIBUTING.md) — setup, quality gates, visual
  checks and the pull-request process.
- [../CLAUDE.md](../CLAUDE.md) — the operating manual for agents: architecture
  rules, code quality, delegation, and links to the detail.
- [../AGENTS.md](../AGENTS.md) — the entry point for agents other than Claude
  Code.
- [WORKFLOW.md](./WORKFLOW.md) — the three loops (backlog, pull request,
  mission) every change runs through, as lux applies the org standards.
- [formal-verification.md](./formal-verification.md) — when a change needs a Z
  specification, and the steps to model-check it.
- [releasing.md](./releasing.md) — the release command, version step, trusted
  publishers and plugin packaging.
- [../tests/CLAUDE.md](../tests/CLAUDE.md) — the test pyramid, the slow class
  and the round-trip acceptance procedure for element kinds.
- [demo-stack.md](./demo-stack.md) — `make demo-stack`: an isolated Hub and
  Display on a virtual X screen, for checking a branch's pixels and driving
  its interactions.
- [workspace.md](./workspace.md) — five Python distributions: four release
  targets (including Files) and the optional workspace-only `punt-lux-test`
  applet.
- [library.md](./library.md) — the Python library: `LuxClient`, the persistent
  `LuxHubClient` listener, and the Hub's MCP endpoint.
- [Three in a row example](../examples/three-in-a-row/README.md) — the native Lux
  and Textual versions of the same game.
- [service-lifecycle.md](./service-lifecycle.md) — restart readiness checks,
  launchd recovery and terminal service wiring.
- [../CODE_OF_CONDUCT.md](../CODE_OF_CONDUCT.md) — the code of conduct.

## Reference

- [reference.md](./reference.md) — every command, slash command, MCP tool and
  element kind.
- [api-reference/index.md](./api-reference/index.md) — the Python API
  reference for the client and its accessors, built by `make build-api-docs`
  from [../mkdocs.yml](../mkdocs.yml).
- [Plugin sources](../plugins/README.md) — where to edit, build, and check
  the Claude Code, Devin, OpenCode, and Pi integrations.
- [OpenCode plugin](../plugins/opencode/README.md) and
  [Pi extension](../plugins/pi/README.md) — host commands and verification.
- [terminal-known-limitations.md](./terminal-known-limitations.md) — what the
  terminal does not do.
- [imgui/primitive-catalog.md](./imgui/primitive-catalog.md) — Dear ImGui and
  ImPlot widgets and primitives, researched on the date in its header.
- [../CHANGELOG.md](../CHANGELOG.md) — release history.
- [assets/](./assets/) — screenshots used by the README and guides.

## Architecture

Target — what the design converges on:

- [architecture/target/README.md](./architecture/target/README.md) — how the
  target documents fit together.
- [architecture/target/target.md](./architecture/target/target.md) — the
  canonical target: the Hub owns the scenes, the Display holds a replica, and
  interactions route back to the Hub.
- [architecture/target/topology.md](./architecture/target/topology.md) — the
  processes and their connections.
- [architecture/target/crosshost.md](./architecture/target/crosshost.md) —
  multi-Hub addressing (DES-089, DES-100) and cross-host transport and trust
  (DES-090).
- [architecture/target/ui-model.md](./architecture/target/ui-model.md) — the
  UI model: elements, scenes, frames and handlers.
- [architecture/target/element-contract.md](./architecture/target/element-contract.md)
  — the contract every element kind satisfies.
- [architecture/target/introspection-api.md](./architecture/target/introspection-api.md)
  — the introspection and control operations.

Current — what the code does:

- [architecture/overview.md](./architecture/overview.md) — the rendering model,
  handler dispatch, tiers, module table and vision, in brief.
- [architecture/system.tex](./architecture/system.tex) →
  [pdf](./architecture/system.pdf) — the current system, including the
  identity ladder, multi-Hub aggregation, and cross-host transport and trust
  (DES-089, DES-090).
- [architecture/display-connection-thread.md](./architecture/display-connection-thread.md)
  — the Display's connection thread, which answers the Hub between painted
  frames (PL-2239).
- [architecture/owned-frame-lifecycle.md](./architecture/owned-frame-lifecycle.md)
  — the implemented lifecycle of owner-ended frames (PL-2244).
- [architecture/terminal-lifecycle.md](./architecture/terminal-lifecycle.md) —
  the terminal session lifecycle, namespace and menu.
- [architecture/claude-wake.md](./architecture/claude-wake.md) — how a click
  in a Lux window wakes an idle Claude Code session.
- [architecture/repo-files.md](./architecture/repo-files.md) — Files, the
  browser for one repository: what it shows, what it refuses, and how it runs.
- [architecture/display-server.tex](./architecture/display-server.tex) →
  [pdf](./architecture/display-server.pdf) — a Z model of the Display's frame
  handling; refinement tests hold the Display code to it.
- [architecture/navigation-mockup.html](./architecture/navigation-mockup.html)
  — a historical mockup of three ways to find a window in the terminal menus.
- [architecture/workspace-extraction.json](./architecture/workspace-extraction.json)
  — module and import-edge counts for the split into the service and client
  packages.

Spike findings — experiments and their limits:

- [architecture/spikes.md](./architecture/spikes.md) — what the Lux spikes
  tested, what was decided, and what remains unproven.
- [architecture/terminal-via-hub-spike.md](./architecture/terminal-via-hub-spike.md)
  — measurements of carrying terminal bytes through the Hub against the direct
  socket, on one host and across two, and the ruling (PL-2443).
- [architecture/network-connectivity-spikes.md](./architecture/network-connectivity-spikes.md)
  — five standalone connectivity and mTLS enrollment experiments.
- [architecture/trust-enrollment-spikes.md](./architecture/trust-enrollment-spikes.md)
  — trust, enrollment and authorization experiments and follow-up proof points.
- [architecture/l2-l3-component-spikes.md](./architecture/l2-l3-component-spikes.md)
  — component experiments for Hub history, delivery, trust, and Display recovery.

## Formal specifications

Each model is a Z specification in [specs/](./specs/), type-checked with
`fuzz` and model-checked with ProB. The files in `specs/` follow one pattern:

- `<model>.tex` — the specification; `<model>.pdf` beside it when built.
- `<model>_<defect>_buggy.tex` (and `.pdf`) — a fidelity variant: the model
  with the fix removed, which must reproduce the defect the design closes.
- `<model>_coverage.md` — the coverage audit mapping the model's test
  partitions to tests.
- [specs/verification/](./specs/verification/) — recorded `fuzz` and ProB
  runs.
- [specs/commit_on_idle_variants/](./specs/commit_on_idle_variants/) —
  fidelity variants
  of `commit_on_idle_reconciliation.tex` kept as patches.

`make check-models` checks readiness, Display lifecycle, peripheral registry,
frame visibility, terminal lifecycle, terminal relay, terminal tunnel, terminal
input hold, client calls, retry tokens, late-Display grace, commit-on-idle,
OpenCode sessions, inbox notices, and OpenCode wake. Re-run a model's checks
whenever the code it models changes.

Display and Hub lifecycle:

- `display_lifecycle` — the Display singleton's spawn, reap and bind: no
  live socket unlinked, no two winners, no deadlock (DES-037, DES-038).
- `display_restart_readiness` — a restart reports success only after a
  replacement listener is seen.
- `display_linkage` — the Hub never spawns the Display; it dials, holds
  content and retries.
- `display_crash_loop` — a scene that keeps crashing the Display is
  quarantined (DES-085).
- `crash_attribution` (with `crash_attribution_inflight_ack_drain`) — which
  scenes the Hub charges when the Display dies.
- `late_display_grace` — tells a late Display from a wedged or non-draining
  one after a write that moves no byte.
- `hub_replicator` — Hub-to-Display replication: coalescing, torn-read
  exclusion, send-failure recovery.
- `peripheral_registry_lifecycle` — the Hub's peripheral registry.
- `hub_display_reconciliation` — manifest reconciliation and single-owner
  preemption (DES-068).
- `reconciliation_hub_reject` — the Display converges to the Hub's value when
  the Hub rejects a commit.
- `scene_id_namespacing` — connection-scoped store keys (DES-086).
- `scene_replacement_drain` — interactions queued for removed elements are
  discarded.
- `patch_application`, `patch_atomicity` — no patch terminates the Display; a
  failed patch leaves no partial state.

Connections, listeners and menus:

- `listen_lifecycle` — WebSocket listen-leg ownership across reconnects.
- `listener_lifecycle`, `listener_locks` — the Hub-to-Display listener and
  its lock order.
- `dial_settlement` — how a dial is ended and settled.
- `connection_lease_reaping` — client-registry lease reaping.
- `crosshost_connection_lifecycle`, `crosshost_hubid_preemption` — cross-host
  transport (DES-090); one audit, `crosshost_transport_coverage.md`.
- `client_calls`, `client_calls_locks` — the Hub's typed request to a
  provider client (DES-107).
- `menu_lifecycle`, `menu_lifecycle_delivery`, `menu_lifecycle_bounded_inbox`
  — agent menus, inbox delivery and the inbox bound (DES-098).
- `menu_presence`, `menu_presence_locks` — which sessions earn a Projects-menu
  entry.
- `writer_publish_generation` — no session-writer put crosses a generation.
- [OpenCode sessions](specs/opencode_sessions_coverage.md) — conversation
  ownership, permission races and event delivery across reconnects.
- `applet_session_claim` — one applet serves a session.
- `topic_recv_wait` — a `topic_recv` wait and the events it takes.

Frames, popups, trees and inputs:

- `frame-visibility-lifecycle` — frame visibility, focus and the close button
  (DES-065, DES-088, DES-103).
- `frame-visibility-end-requests` — the split of client content writes from
  user end requests.
- `frame_expiry` — frame TTL expiry.
- `frame_info_popup` — the frame-info glyph and its popup.
- `popup_lifecycle` — modal and dialog popups across Hub, ImGui and Display.
- `tab_bar_selection` — tab-bar selection.
- `header_toggle_reconciliation` — a collapsing header's open state.
- `tree_node_open_holds` — tree branch open state held across a click.
- `tree_lazy_children` — unloaded tree folders and their children.
- `commit_on_idle_reconciliation` — commit-on-idle for continuously edited
  inputs.

Terminals:

- `terminal_lifecycle` — terminal sessions across the daemon, its helper and
  the Display's replicas.
- `terminal_release`, `terminal_reopen` — releasing and reopening replicas.
- `terminal_relay_lifecycle` — the retired terminal byte relay: pairing and
  closing the two legs of each connection.
- `terminal_tunnel_lifecycle` — the stream each Hub opens to the Display for its
  terminals: dial, adoption, replacement and teardown (DES-164).
- `terminal_hub_retirement` — dropping the Display's link and replica pool for a
  Hub that has gone (DES-164).
- `pty_attach`, `pty_child`, `pty_credit`, `pty_daemon`, `pty_peer`,
  `pty_restart` — the terminal daemon: attach, child reaping, viewer credit,
  lifetime, peers and restart.
- `new_tokens` — the daemon's memory of retry tokens (DES-107).

## Standards and scorecards

- [standards/python-oo.md](./standards/python-oo.md) — Lux's OO
  implementation standard and the ratchet that enforces it.
- [standards/oo-ratchet.md](./standards/oo-ratchet.md) — how to work with the
  ratchets, and why they exist.
- [standards/python-oo-scorecard.md](./standards/python-oo-scorecard.md) —
  how far the code meets that standard.

## Decision records

- [../DESIGN.md](../DESIGN.md) — the ADR log (`DES-NNN`), appended in order.
  Consult it before proposing a design.
- [adr/README.md](./adr/README.md) — terminal decision records `0001`–`0005`,
  `0007` and `0008`: engine, binding, row decode, input encoders, cell
  geometry, independent owner, and the New terminal launcher.

## Product

- [../prfaq.tex](../prfaq.tex) → [pdf](../prfaq.pdf) — the Working Backwards
  PR/FAQ: product direction.

## Concepts (not adopted)

None of these is a plan or guides implementation.

- [concepts/pharo-inspiration.md](./concepts/pharo-inspiration.md) — a
  Pharo-centered display server.
- [concepts/self-extending-display.md](./concepts/self-extending-display.md) —
  a display server that extends itself.
- [concepts/extension-architecture.tex](./concepts/extension-architecture.tex)
  → [pdf](./concepts/extension-architecture.pdf) — an extension system.
- [concepts/vox-rooms/README.md](./concepts/vox-rooms/README.md) — Vox Rooms,
  a product concept with its PR/FAQ, review notes, mockups and prototype.
