# Architecture overview

## What is implemented

- The Hub/Display split runs: the Hub (`luxd-hub`) owns every scene, menu and
  session, and the Display (`luxd-display`) renders a replica.
- Every wire element kind is an `Element` subclass with its own JSON codec
  (the Element-ABC contract in `docs/architecture/target/element-contract.md`).
- Interactions on the Display run the real handler on the Hub (D21, below).
- The target documents also describe capabilities no entry point wires yet;
  `docs/architecture/system.tex` is the record of what the code does.

## Rendering model

Lux has multiple front doors into the Hub, especially MCP tools and direct
client APIs. Clients submit UI to the Hub, the Hub installs authoritative UI
objects into `HubDisplay`, and the Hub executes the real handlers. The Hub may
host long-lived headless app UIs as well as ad hoc agent-produced UIs.

App-level business logic flows through the Hub-managed publish/subscribe
channel, which is separate from the UI observer mechanism. A Hub-side handler
or a timer may publish app-defined topics such as `openTicket`,
`closeTicket`, or `markTicketInProgress`.

The Display receives a full copy of the UI it is rendering. It wraps handlers
for remote dispatch so interactions route back to the owning Hub instead of
executing locally. The default replication model is whole-UI resend on change:
if a rendered UI changes, the Hub can resend the whole affected UI and the
Display replaces its copy.

UI state crosses the Hub/Display boundary; render calls do not. Scene trees,
updates, serialized Lux element objects, and remote interaction messages may
cross the wire. ImGui calls and other renderer operations stay local to the
Display.

## Two-tier handler dispatch (D21)

The Hub says: "I am sending you a copy of a UI. If anyone interacts with it, I
will do the work." The Display says: "I will render that copy and forward
interactions back to the Hub." When the Hub sends a new scene, the Display
forgets the old one completely and repeats the cycle.

One event type (`ButtonClicked`), same element state on both tiers:

- **Hub:** `elem.fire(ButtonClicked)` → real handler runs (call_model → DialogModel, publish → Hub.publish)
- **Display:** `elem.fire(ButtonClicked)` → wrapped handler sends `RemoteEventHandlerInvocation` to Hub → Hub resolves element → fires real handler on its copy

The Hub and Display are separate processes, potentially on separate machines.
The MCP tool or client API talks to the Hub, not to the Display. The Hub
manages Display communication.

When a handler mutates Hub-side state (e.g., dialog dismissed via `mark_removed`), the Hub re-pushes the full scene tree to the Display. ImGui handles the diff — it renders whatever the current scene tree is.

## Key architectural boundary: protocol vs. rendering

Shared domain values, elements, messages, and framing live in
`punt_lux.wire.model`. Hub state and replication live in `punt_lux.hub`.
PTY execution lives in `punt_lux.pty`; its shared stream contracts live in
`punt_lux.wire.stream`. Shared patch requests and their validation errors
belong in `wire.model.patch_batch` and `wire.model.write_errors`, not Hub. The
model facade's `Element` is the wire union; `ElementProtocol` is the
structural interface, the `Element` class from `wire.model.element`.
`ConnectionId` and `ProgrammerError` live in kernel; protocol-aware display
socket/process lifecycle belongs to `service.display_paths`. No alias module
re-exports a symbol under a second path.
Protocol version `0.20` (`PROTOCOL_VERSION` in `wire/model/messages/lifecycle.py`)
requires scene elements as per-kind JSON with the `remote_handlers` table (no
pickles, DES-111; a tree declares `node_toggled`, an interactive canvas
`region_selected` with the marks it can leave, and a markdown block `link_clicked`, `wikilink_clicked`
and `heading_clicked`, and a terminal `path_clicked` there), the two-state
frame visibility, the frame generation on every scene, and a sequence number on every Hub-to-Display frame, which the
Display answers with `AcceptedMessage` or `RejectedMessage`. A Display on a
different protocol version must be restarted before it accepts scenes (on the
operator's install the leader runs `make restart` from `main`; on a branch,
restart the demo stack).

The **JSON protocol** (the `wire/model/` package — `elements/`, `messages/`) is the API. Agents describe what they want as a tree of typed elements — tables, text, plots, groups, buttons, sliders, etc. The **rendering layer** (the `display/` package — `render_loop.py`, the per-kind adapters in `display/renderers/imgui/`, `replica/menu_replica.py`, `texture_cache.py`, `idle_screen.py`) consumes the protocol and paints ImGui widgets. Changes to the protocol are contract changes — every consumer (agents, tests, the display) depends on them. Changes to rendering are implementation — they affect only the display process.

This separation means: protocol bugs break agents. Rendering bugs break the display. They overlap only when a new element kind is added (protocol + rendering in a single coordinated change).

## Three-tier distributed architecture

- **`luxd-display`** — ImGui renderer. Receives element objects from the Hub, wraps their handlers in a `RemoteDispatchGroup` (`wire/model/handlers/remote_dispatch.py`), renders every frame. A connection thread owns the sockets and answers the Hub between painted frames. Native dependencies (`imgui-bundle`, `numpy`, `Pillow`) live here behind the `[display]` optional extra.
- **`luxd-hub`** — Session hub. Fronts everything through the typed `Operations` facade; owns scenes, menus and client sessions; and serves MCP (streamable HTTP), REST and the WebSocket listen leg. It sends replicas to the Display and dispatches interactions back to their owners.
- **`luxd-pty`** — Owns shells and scrollback independently of the Hub. Its terminal helper is a Hub client; the Hub relays the Display's terminal stream over a separate local Unix socket to the daemon. `lux terminal restart` preserves shells on a successful handover unless given `--end-programs`.
- **`lux-trust`** — Go provisioning CLI, not a daemon. The matching installer uses `lux-trust local` to set up loopback trust; `accept` and `join` pair additional hosts.
- **Lux applets** — Standalone library clients (REST and WebSocket) that own menu entries and service clicks. These include the Files daemon and optional workspace-only `lux-test` applet. Other tools can ship their own, such as Vox's music player and z-spec's on-demand renderer.

Claude Code calls the Hub's MCP tools directly and uses a separate notice
proxy for wake. OpenCode and native Pi have packaged integrations; the
published Pi installer path is skills-only. Devin's plugin archive bundles
its manifest, MCP configuration and the shared Lux skill. See the
[plugin catalog and packaging notes](../../plugins/README.md).

Direct mTLS is the same Hub-to-Display path on one host and across hosts
(DES-179). Each Hub dials separate content and terminal connections; a
Hub with a configured TLS endpoint does not fall back to Unix if that
endpoint is unreachable. The unconfigured and published legacy paths
can still use Unix sockets, including the published SSH socket tunnel.
That tunnel is distinct from using SSH only to enroll a Hub (DES-180).

If an interruption may have left a partial terminal input line, the
Display shows a quiet pause line and waits for Ctrl+Shift+Space to resume.

The target documents for this split are
`docs/architecture/target/target.md`,
`docs/architecture/target/topology.md`, and
`docs/architecture/target/ui-model.md`. The shipped core includes
`HubDisplay`, Hub-scoped pub-sub, and every wire element kind on the ABC path
with remote handler wrapping and Hub-side re-dispatch.

## Key packages and modules

Paths are relative to the `punt_lux` namespace package, which spans two source
roots: `src/punt_lux/` (Hub, Display, PTY, CLI, tools, REST, operations,
service) and `packages/punt-lux-client/src/punt_lux/` (`kernel/`, `wire/`,
`client/`, `applets/`). The five Python workspace members also include
`punt-service` (supervisor backends and `ServiceSpec`), `punt-lux-files` and
`punt-lux-test`. The Go `lux-trust` executable builds separately.

| Module | Responsibility |
|--------|---------------|
| `service/` | Lux's install and daemon lifecycle: service managers, stale-install sweeps, project config, permissions, hook decisions and diagnostics |
| `kernel/` | Shared implementation primitives: timing, tracing, bounded I/O, process/connection identity, credentials and code runtime |
| `kernel/display_defaults.py` | Shared display round-trip timeout, independent of Hub implementation |
| `hub/luxd.py`, `hub/mcp_*.py`, `hub/ws_*.py`, `hub/hub_{composition,lifespan}.py` | Hub gateway, transports, sessions and lifetime composition |
| `hub/terminal_tunnel.py` | `TerminalTunnel` — dials the Display for terminal bytes and pipes that stream to this Hub's `luxd-pty` |
| `display/luxd_display.py`, `display/__main__.py` | Display renderer entry point and module executable; `service/display_foreground.py` owns foreground launch without a CLI-to-Display import |
| `cli/hook_cli.py` | Log-sink setup for the hidden `lux hook` commands |
| `service/terminal_service.py`, `service/terminal_enablement.py` | Terminal supervisor registration and opt-in lifecycle, independent of PTY execution |
| `commands/` | Separate shared execution/formatting layer allowed to import only kernel and wire; both Hub and CLI may import it |
| `kernel/hub_paths.py`, `kernel/hub_defaults.py` | Process-independent Hub metadata paths, liveness checks and default port, shared by lifecycle and transport clients |
| `display/render_loop.py` | `RenderLoop` — ImGui render loop and coordinator |
| `display/connection/` | `ConnectionThread` — owns every Display socket, accepts and answers numbered frames, and hands arrivals to the render thread |
| `display/renderers/imgui/` | Per-element-kind ImGui adapters (one module per kind; every leaf inherits `LeafRenderer`) |
| `display/replica/` | The Display's replica of what the Hub sent: `SceneReplica` (scene state, frame composition), `FrameBook`, `WidgetStateStore`, `MenuReplica` (the replicated menus, rendered in both the application bar and the World panel) |
| `display/texture_cache.py` | Image texture upload with bounded LRU eviction (`TextureLru`) and a coupled data-key memo |
| `display/idle_screen.py` | Idle splash when no scene is active |
| `wire/model/elements/*.py` | JSON element types, all on the Element-ABC path — one module per kind, each with a sibling `<kind>_codec.py` except `terminal`, whose codec is in `terminal.py`; `AbcKindNames` lists every kind |
| `wire/model/messages/*.py` | Wire message types across modules: lifecycle, scene, menu, introspect, `observer` (Agent Subscribe), `remote_invocation` (D21 `RemoteEventHandlerInvocation`), registry |
| `operations/` | Hub-owned `Operations` facade, `HubPorts`, and concern classes; public request/result values live in `wire/operations/` |
| `wire/operations/`, `wire/ops/` | Public operation requests/results and per-family operation Protocols, shared by SDK and commands without loading the Hub |
| `service/service_spec.py` | `HUB_SPEC` and `DISPLAY_SPEC`: Lux's daemon identities and supervisor policy, as `punt_service.ServiceSpec` values for the reusable launchd/systemd backends |
| `service/lux_app.py` | `LuxApp`: installs, updates and removes the macOS app the Display runs as; its launcher source is `macos/launcher.c` |
| `rest/` | Typed FastAPI app on luxd (`RestSurface`, one router per concern in `RestRouters`, one `OpError`→HTTP table) |
| `client/facade.py` | `LuxClient` — public library facade; its private REST transport serves the CLI and library |
| `client/` | Runtime-isolated SDK: WebSocket/HTTP transports and direct async operation-port accessors; no commands or Hub imports |
| `wire/model/identity_headers.py`, `wire/model/header_value.py` | Shared identity-header contract and header encoding, used by both SDK and Hub adapters |
| `wire/model/client_identity.py`, `wire/model/applet_name_format.py` | Shared client identity declaration and applet-name contract, independent of Hub behavior |
| `tools/server.py` | FastMCP instance and per-session identity binding; transport lifecycle lives in `hub/mcp_transport.py` and `hub/mcp_session.py` |
| `tools/{read,write,composite,display_write,subscribe}_tools.py` | MCP tool definitions — zero-logic adapters over the `Operations` facade, split by concern |
| `hub/display_link.py` | `DisplayLink` — the Hub's content link to the Display over the configured endpoint |
| `applets/` (in `packages/punt-lux-client/src/punt_lux/`) | Lux applet support (DES-063): `AppletLeg` (listener + register-on-connect + click servicing), `SessionWatch` (parent-pid lifetime) |

The wire element kinds cover ImGui's core primitives plus the `terminal` element. Primary consumers: tables (`client.scene.table()`), dashboards (`client.scene.show()`), custom rendering (`draw` element). `SplitPaneElement` is a `GroupElement` refinement with the same JSON kind, not a separate wire kind.

Start with `docs/architecture/target/target.md`. Use
`docs/architecture/target/ui-model.md` for the authoritative UI model and
`docs/architecture/target/topology.md` for the target process model.

## Vision

**v1 (current):** A display canvas for agents and applets — tables, data, dashboards — **plus agent↔user interaction**: the agent can ask the user a question and receive the response. Hub-side handler dispatch plus `recv`/`publish` (the Dialog/Checkbox/Button path) implements that loop. The protocol is the API — agents describe JSON, Lux renders it.

**v2 (future):** **Full ImGui element coverage** — every ImGui widget available as a Lux element — evolving toward a Pharo-inspired live environment where MCP is the message bus and Lux is the Morphic rendering layer (agent introspects and reshapes UI at runtime; system browser, inspector, workspace).

**Guiding constraint:** v1 hones the data-display core and the ask-user/get-response interaction loop. Completeness of the ImGui element set is a **v2 goal** — new element-kind work is tracked with the `v2` Linear label and does not block v1. **Lux applets are in scope** (operator ruling 2026-08-01, DES-063): external programs on the library client owning menu entries — tool-shipped ones in each tool's own repo (vox's music player). What stays out of scope: applications running inside the display process, and in-display code execution.
