# Lux

Part of [Punt Labs](https://github.com/punt-labs). This repo must be checked out inside the `punt-labs/` workspace meta-repo so that org-wide configuration loads via Claude Code's ancestor directory walk:

- **`punt-labs/CLAUDE.md`** — org workflow, delegation model, Linear issue tracking, tool configuration
- **`.claude/rules/python-*.md`** (repo-local) — the canonical Python OO coding rules, scoped via `paths:` frontmatter (load on-demand when `.py` files are touched)
- **`punt-labs/.envrc`** — git identity, API keys from platform keychain
- **`punt-kit/standards/`** — canonical reference docs

If cloned outside the workspace, these rules and configuration will not be present.

**OO Python standards adopted 2026-05-13.** How far the code meets them is measured by the OO ratchet (`make check-oo`) and recorded in [`docs/standards/python-oo-scorecard.md`](docs/standards/python-oo-scorecard.md). Every commit must improve OO scores, never regress. Do not match existing code patterns that violate the rules — write new code to the standard and improve touched files incrementally.

Lux is a **visual output window for Claude Code**. Vox gives agents a voice; Lux gives agents a screen. Clients submit UI to the Hub over MCP or REST; the Hub replicates element trees to the ImGui Display over Unix socket IPC.

- **Package**: `punt-lux`
- **Executables**: `lux` (CLI), `luxd-hub` (Hub daemon), `luxd-display` (Display renderer), `luxd-pty` (terminal daemon)
- **MCP server**: `luxd` serves streamable HTTP at `/mcp`; the plugin connects directly (no per-session process)
- **Python**: 3.13+, managed with `uv`

## Mandatory Reading

The authoritative process document, [`docs/WORKFLOW.md`](docs/WORKFLOW.md), is
`@`-imported so it stays in context every session — it is the one place the
three development loops are specified, and no other file repeats them. On any
design conflict, [`target.md`](docs/architecture/target/target.md) wins. The
full linked index is in [Key Documents](#key-documents) below.

@docs/WORKFLOW.md

Two more governing documents are **non-autoloaded references** — linked,
not `@`-imported, because each is reachable on demand and loading it every
session costs context:

- [`docs/README.md`](docs/README.md) — the docs map: every document in the
  repository, grouped by class. Read it when the documentation feels
  contradictory or you need the right doc for a question; it is an index, not
  a per-turn rule.
- [`target.md`](docs/architecture/target/target.md) — the canonical design
  target, authoritative on any design conflict. Read it before
  any architecture decision or design proposal (and see the `DESIGN.md` ADR-log
  consult rule in `docs/WORKFLOW.md`).

These org-wide standards from the `punt-kit` sibling repo govern how Punt Labs
tools are built. They are **non-autoloaded
references** — linked, not `@`-imported — because each is already carried
per-turn by the `.claude/rules/python-*.md` files (`paths: ["**/*.py"]`) that
auto-load the moment an agent touches a `.py` file. The full standards are one
link away; consult them when a per-turn rule does not settle the question:

- [`python.md`](../punt-kit/standards/python.md) — the Python standard,
  including the mandatory OO ratchet lux runs. Carried per-turn by the 23
  `.claude/rules/python-*.md` rules.
- [`oo.md`](../punt-kit/standards/oo.md) — the object-oriented stance lux's
  Python answers to. Carried per-turn by `python-oo-adoption.md`,
  `python-oo-design-requirements.md`, `python-cohesion.md`,
  `python-coupling.md`, `python-encapsulation.md`, and
  `python-design-patterns.md`.
- [`architecture.md`](../punt-kit/standards/architecture.md) — the
  engine-and-clients model lux **is**: the Hub is the engine, the Display a
  decomposition of that one engine, and the MCP tools, CLI, library, and REST
  its thin clients. Carried per-turn by `python-package-architecture.md`.

## Read This First

Two kinds of architecture document exist, and they answer different questions:

- **Target architecture** — `docs/architecture/target/target.md` and its
  siblings: what the design must converge on. On any design conflict, the
  target wins.
- **Current architecture** — `docs/architecture/system.tex`
  (→ `system.pdf`): what the code does today.

Other entry points:

- **Docs map:** `docs/README.md`
- **Coding standard:** `docs/standards/python-oo.md`
- **Decision log:** `DESIGN.md`

Do not infer the intended architecture from whichever file you opened first.
For implementation work, agents must keep two things apart:

- **current behavior** — what the code and tests do today
- **target architecture** — what the code must converge on

Do not build on an existing structure just because it is present in the tree.
When making design decisions, align new work with
`docs/architecture/target/target.md`.
When writing Python, follow `docs/standards/python-oo.md`.

## Architecture

### What is implemented

- The Hub/Display split runs: the Hub (`luxd-hub`) owns every scene, menu and
  session, and the Display (`luxd-display`) renders a replica.
- Every wire element kind is an `Element` subclass with its own JSON codec
  (the Element-ABC contract in `docs/architecture/target/element-contract.md`).
- Interactions on the Display run the real handler on the Hub (D21, below).
- The target documents also describe capabilities no entry point wires yet;
  `docs/architecture/system.tex` is the record of what the code does.

### Rendering model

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

### Two-tier handler dispatch (D21)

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

### Key architectural boundary: protocol vs. rendering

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
Protocol version `0.12` (`PROTOCOL_VERSION` in `wire/model/messages/lifecycle.py`)
requires scene elements as per-kind JSON with the `remote_handlers` table (no
pickles, DES-111; a tree declares `node_toggled` and a markdown block
`link_clicked`, `wikilink_clicked` and `heading_clicked` there), the two-state
frame visibility, the frame generation on every scene, and a sequence number on every Hub-to-Display frame, which the
Display answers with `AcceptedMessage` or `RejectedMessage`. A Display on a
different protocol version must be restarted before it accepts scenes (on the
operator's install the leader runs `make restart` from `main`; on a branch,
restart the demo stack).

The **JSON protocol** (the `wire/model/` package — `elements/`, `messages/`) is the API. Agents describe what they want as a tree of typed elements — tables, text, plots, groups, buttons, sliders, etc. The **rendering layer** (the `display/` package — `render_loop.py`, the per-kind adapters in `display/renderers/imgui/`, `replica/menu_replica.py`, `texture_cache.py`, `idle_screen.py`) consumes the protocol and paints ImGui widgets. Changes to the protocol are contract changes — every consumer (agents, tests, the display) depends on them. Changes to rendering are implementation — they affect only the display process.

This separation means: protocol bugs break agents. Rendering bugs break the display. They overlap only when a new element kind is added (protocol + rendering in a single coordinated change).

### Three-tier distributed architecture

- **`luxd-display`** — ImGui renderer. Receives element objects from the Hub, wraps their handlers in a `RemoteDispatchGroup` (`wire/model/handlers/remote_dispatch.py`), renders every frame. A connection thread owns the sockets and answers the Hub between painted frames. Native dependencies (`imgui-bundle`, `numpy`, `Pillow`) live here behind the `[display]` optional extra.
- **`luxd-hub`** — Session hub. Fronts everything through the typed `Operations` facade (`operations/`); stores authoritative scenes in `HubDisplay`, menus in `HubMenuRegistry`, and sessions in `HubClientRegistry`; serves MCP (streamable HTTP) and REST (FastAPI, same port) as thin adapters; pushes replicas to the display via the HubReplicator; receives and dispatches remote handler invocations from display clicks. The CLI is a third thin client over REST (`LuxClient`). The plugin's MCP config connects directly to `http://127.0.0.1:8430/mcp` — no per-session process in the tool path.
- **Lux applets** — standalone programs on the library client (REST + the WebSocket listen leg) that own menu entries and service clicks (DES-063). Species: machine-global daemon (vox's music player, in the vox repo), on-demand renderer (z-spec). Applet support code (`AppletLeg`, `SessionWatch`) lives in `packages/punt-lux-client/src/punt_lux/applets/`. The Lux core ships few applets, if any (DES-122): today only the Terminal menu helper that `luxd-pty` starts (`punt_lux.pty.menu_entry`). Lux may ship more applets of its own, each as a discrete package, and other repos ship theirs the same way.

The target documents for this split are
`docs/architecture/target/target.md`,
`docs/architecture/target/topology.md`, and
`docs/architecture/target/ui-model.md`. The shipped core includes
`HubDisplay`, Hub-scoped pub-sub, and every wire element kind on the ABC path
with remote handler wrapping and Hub-side re-dispatch.

### Key packages and modules

Paths are relative to the `punt_lux` namespace package, which spans two source
roots: `src/punt_lux/` (Hub, Display, PTY, CLI, tools, REST, operations,
service) and `packages/punt-lux-client/src/punt_lux/` (`kernel/`, `wire/`,
`client/`, `applets/`). The supervisor backends and `ServiceSpec` are a third
distribution, `packages/punt-service/src/punt_service/`.

| Module | Responsibility |
|--------|---------------|
| `service/` | Lux's install and daemon lifecycle: service managers, stale-install sweeps, project config, permissions, hook decisions and diagnostics |
| `kernel/` | Shared implementation primitives: timing, tracing, bounded I/O, process/connection identity, credentials and code runtime |
| `kernel/display_defaults.py` | Shared display round-trip timeout, independent of Hub implementation |
| `hub/luxd.py`, `hub/mcp_*.py`, `hub/ws_*.py`, `hub/hub_{composition,lifespan}.py` | Hub gateway, transports, sessions and lifetime composition |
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
| `rest/` | Typed FastAPI app on luxd (`RestSurface`, one router per concern in `RestRouters`, one `OpError`→HTTP table) |
| `client/facade.py` | `LuxClient` — public library facade; its private REST transport serves the CLI and library |
| `client/` | Runtime-isolated SDK: WebSocket/HTTP transports and direct async operation-port accessors; no commands or Hub imports |
| `wire/model/identity_headers.py`, `wire/model/header_value.py` | Shared identity-header contract and header encoding, used by both SDK and Hub adapters |
| `wire/model/client_identity.py`, `wire/model/applet_name_format.py` | Shared client identity declaration and applet-name contract, independent of Hub behavior |
| `tools/server.py` | FastMCP instance and per-session identity binding; transport lifecycle lives in `hub/mcp_transport.py` and `hub/mcp_session.py` |
| `tools/{read,write,composite,display_write,subscribe}_tools.py` | MCP tool definitions — zero-logic adapters over the `Operations` facade, split by concern |
| `hub/display_link.py` | `DisplayLink` — the Hub's (luxd's) sole Unix-socket client to the display; constructed only in `hub/clients.py`, guard-enforced |
| `applets/` (in `packages/punt-lux-client/src/punt_lux/`) | Lux applet support (DES-063): `AppletLeg` (listener + register-on-connect + click servicing), `SessionWatch` (parent-pid lifetime) |

The wire element kinds cover ImGui's core primitives plus the `terminal` element. Primary consumers: tables (`client.scene.table()`), dashboards (`client.scene.show()`), custom rendering (`draw` element). `SplitPaneElement` is a `GroupElement` refinement with the same JSON kind, not a separate wire kind.

Start with `docs/architecture/target/target.md`. Use
`docs/architecture/target/ui-model.md` for the authoritative UI model and
`docs/architecture/target/topology.md` for the target process model.

### Vision

**v1 (current):** A display canvas for Claude Code agents — tables, data, dashboards — **plus agent↔user interaction**: the agent can ask the user a question and receive the response. Hub-side handler dispatch plus `recv`/`publish` (the Dialog/Checkbox/Button path) implements that loop. The protocol is the API — agents describe JSON, Lux renders it.

**v2 (future):** **Full ImGui element coverage** — every ImGui widget available as a Lux element — evolving toward a Pharo-inspired live environment where MCP is the message bus and Lux is the Morphic rendering layer (agent introspects and reshapes UI at runtime; system browser, inspector, workspace).

**Guiding constraint:** v1 hones the data-display core and the ask-user/get-response interaction loop. Completeness of the ImGui element set is a **v2 goal** — new element-kind work is tracked with the `v2` Linear label and does not block v1. **Lux applets are in scope** (operator ruling 2026-08-01, DES-063): external programs on the library client owning menu entries — tool-shipped ones in each tool's own repo (vox's music player). What stays out of scope: applications running inside the display process, and in-display code execution.

## Logging

The CLI, Hub (including HTTP MCP), Display, terminal daemon, Python hook
dispatcher, and detached helpers all share the private, rotating
`~/.punt-labs/lux/logs/lux.log` sink. Filter by logger name to distinguish
subsystems. Use the entry-point adapter in `logging_config.py`; libraries
declare module loggers and do not configure sinks. The default durable
level is INFO; set `LUX_LOG_LEVEL=DEBUG` in a process's environment for
more detail. Keep diagnostics free of credentials, content and private
identifiers; final-record redaction is defense in depth.

Hub operation and Display first-paint durations are separate typed usage telemetry in
`~/.punt-labs/lux/telemetry.db`, not diagnostic log records.
`LUX_TELEMETRY=off` or `PUNT_TELEMETRY=off` disables capture.

Do not add ad-hoc debug prints — use the logger at the appropriate level. **Nothing on the per-frame render path may log.** ImGui repaints every element every frame, so one line there is sixty lines per element per second; the `@trace` decorator belongs on event-driven paths (a click, a decode, a send), never on a renderer's `render`. `tests/test_per_frame_tracing.py` enforces this.

## Code Quality

### OO Python is non-negotiable

Default Python — procedural functions operating on dataclasses, `| None` everywhere, `str` fields with comments listing valid values — fails this project's quality bar. The rules in `.claude/rules/python-*.md` exist to correct that bias, and they change a sub-agent's output only when the agent (or the mission author writing a YAML) cites them explicitly. Do not ship procedural code.

**Five rules, cited verbatim in every mission YAML for wire/model/data work:**

1. **Classes own data AND behavior** (PY-OO-5). A dataclass with module-level `_<kind>_to_dict(m)` / `_<kind>_from_dict(d)` functions IS procedural code in dataclass clothing. The functions become `to_dict(self)` instance methods and `from_dict(cls, d)` `@classmethod`s. If you find yourself writing a function that takes a dataclass parameter, reads multiple fields, and returns a derivation — that function belongs ON the class.

2. **Families share via Protocol, not base class.** Structural typing. `runtime_checkable` Protocol with `TYPE: ClassVar[str]`, `to_dict`, `from_dict`. Every wire class satisfies it implicitly. No abstract base. No `BaseElement`. Tests assert `isinstance(x, WireType)` for the family contract.

3. **Composition over inheritance** (PY-IC-1). Shared shapes — e.g., `[x, y]` point pairs across draw commands — become small typed value classes (`Point2`) composed into containing classes, not parent state. Helpers like `_strip_none` are module-level utility functions called from instance methods, not methods of a base class.

4. **No `str` with a comment listing valid values.** Replace with `Literal[...]`. `layout: str = "rows"  # "rows" | "columns" | "grid"` → `layout: Literal["rows", "columns", "grid"] = "rows"`. The comment was the type system giving up; Literal is the actual type. Every `str` field with a comment listing values is a violation. Audit and fix when touching the file.

5. **Reduce `| None` types.** Each Optional is a place the type system gave up. Per-field, ask: is this really "absent", or is it a discriminated state? `color: str | None = None` (meaning "renderer default") → `color: str = "#FFFFFF"`. `error: str | None = None` on a response → discriminated `OkResponse` vs `ErrorResponse`. `path | data` validated one-or-the-other → discriminated `PathImage` vs `DataImage`. Genuinely-optional attributes (e.g., `tooltip`) stay.

**Mission YAMLs for wire/model/data work open with the rules in scope, citing IDs and showing one BEFORE/AFTER example.** Sub-agents inherit the training-data bias toward procedural Python unless the prompt is explicit; explicit means cite-and-show. Don't dispatch a sub-agent on wire/model/data work without these in the YAML's first 20 lines.

### Module-size constraints

**`display/render_loop.py` (`RenderLoop`) must be decomposed further** — it is over the 300-line module target (PY-OO-2). Any PR that adds rendering logic to it without extracting existing code will be rejected.

**Element codecs.** Every element kind has a class-based codec beside its element module (`Json<Kind>Encoder`/`Json<Kind>Decoder` in `<kind>_codec.py`). The remaining procedural corners live in `wire/model/messages/*.py` — fix a message codec onto its class when you touch the file.

**MCP tools.** Every tool under `tools/` (`read_tools.py`, `write_tools.py`, `composite_tools.py`, `display_write_tools.py`, `subscribe_tools.py`) is a grep-provable parse-call-format adapter over the `Operations` facade, and the REST routes are the same adapters over HTTP. New capabilities are added as operations; the MCP tools, REST routes and CLI inherit them.

**Ratchet tooling:** `uv sync` installs the dev-only PyPI package
`punt-oo-ratchet==0.15.0`. The `oo-ratchet oo`, `oo-ratchet coupling`, and
`oo-ratchet suppressions` commands power the Makefile gates; do not embed
copies under `tools/`. Their baselines and audit logs are committed under `.punt-labs/oo-ratchet/`.

**OO ratchet:** `make check-oo` (part of `make check`) compares current OO scores against `.punt-labs/oo-ratchet/oo-baseline.json`. It passes only if no metric regressed on touched files and at least one metric improved. It fails if any metric got worse or nothing improved.

**Why the ratchet exists — and how to work with it, not against it.** The ratchet is a tech-debt paydown mechanism: like paying down a loan, you retire OO debt a bit at a time, on every change, *including in parts of the code unrelated to the feature you came to write*. This is deliberate, and it is counterintuitive because it means **taking on additional scope on purpose**. When you touch a module, the expectation is a real, medium-scale OO improvement to it — extract a class, move behavior onto the data, replace a `str`-with-comment with a `Literal`, kill an Optional — not the smallest possible edit that clears the "at least one metric improved" bar. **Squeezing one trivial change in under the limit and moving on is a failure of the mechanism, even when the check goes green.** A lot of time gets wasted fighting the ratchet over tiny deltas and near-misses; that time should instead go straight into a substantive improvement to the module you are already sitting in. Bigger, deliberate improvements clear the ratchet trivially and pay the debt down far faster than a stream of minimal ones. When in doubt: improve more, not less. Make the medium-scale improvement at every opportunity.

**PRs do not need to be "pure," and purity is never a reason to hold back an improvement.** These PRs are agent-reviewed and squash-merged — the whole branch collapses to one commit on `main`, so the "normal fencing" (one-concern-per-PR, keep-the-diff-minimal, split-out-the-unrelated-bit) does not apply. Do not spend time policing scope: a docs tweak, an OO/complexity paydown, or an adjacent bug fix riding along with a feature PR is welcome, not a violation. **The operator explicitly rejects rules that make it harder to improve code.** If you are in a file and can make it better, do it — never revert or defer a genuine improvement to keep a PR "clean," and never open a separate PR solely for purity. The one real constraint is mechanical, not stylistic: when multiple agents share one worktree, don't let them edit the same uncommitted lines simultaneously — sequence them so no one's work is clobbered. That is about not losing work, not about scope.

Workflow:

1. Write code that improves OO quality on the files you touch.
2. `make check` runs the OO ratchet (`make check-oo`). If it fails, fix the regression.
3. After all checks pass, run `make update-oo` to write the new baseline.
4. Stage `.punt-labs/oo-ratchet/oo-baseline.json` and `.punt-labs/oo-ratchet/oo-audit.jsonl` with your commit — they are committed files.

**Do not negotiate with the ratchet.** Do not edit `.punt-labs/oo-ratchet/oo-baseline.json` by hand. Do not suppress `check-oo`. Do not argue a regression is "acceptable." If the ratchet fails, improve the code until it passes. The ratchet is the quality standard's enforcement — working around it defeats the purpose.

**Org standards override review tools.** Qodo is advisory. When a review suggestion conflicts with rules in `.claude/rules/python-*.md`, the rules win. Read the rules before accepting a reviewer's suggestion. PY-CC-1 (`__new__` as constructor) is the most common conflict.

**Verify outputs, not just metrics.** After writing a file, open it and read the content. `make check` passing does not mean the feature works — it means the code compiles and tests pass. Those are necessary but not sufficient.

- **Read `Makefile` before code changes.** Do this early in every coding session in Lux. Do not guess what the repo’s gates are, do not assume another repo’s workflow applies here, and do not substitute ad-hoc `pytest`, `ruff`, or `mypy` commands for the repo-defined workflow until you have read the Make targets.
- **Run the full quality gate on every code change.** In Lux that means `make check`. Focused commands are fine while iterating, but you are not done, and you must not report a code change as complete, until `make check` passes. If `make check` fails anywhere, fix the failure or explicitly report the remaining blocker.

- `make check-oo` — OO ratchet against baseline.
- `make update-oo` — update baseline and append to audit log after improvements.
- `make report` — full diagnostics including per-file OO breakdown.
- `make metrics` — ABC complexity analysis.
- `make coverage` — test coverage HTML report.

**Makefile note:** the ratchet, lint, type and test targets run through `uv run --extra display`; `check-comments` and `check-docstrings` use `uv run --locked`. pyright runs via `npx pyright` (not `uv run pyright`) because the display extras pull native dependencies that confuse uv's pyright wrapper.

## Testing

### Pyramid

| Layer | Make target | Runs in CI | What it covers |
|-------|-------------|------------|----------------|
| Unit | `make test` | yes | Protocol types, serialization, scene management, element builders, client |
| Integration | `make test-integration` | yes | Socket IPC, cross-component state, the `tests/e2e/` business-event-loop harness |
| E2E | `make test-e2e` | yes (macOS) | CLI, process lifecycle, the launchd install path; no test opens a window |
| Visual | `tools.demo_stack` screenshot | no | What the user sees: run while coding, from the branch's own worktree, read back after every change |

`tests/CLAUDE.md` has the full pyramid, the slow class and the round-trip
acceptance procedure for element kinds.

### Lux is visual first

What a person sees on the Lux screen is the product. If the code is perfect and the UI looks bad, the code is bad. The full rules are in `docs/WORKFLOW.md` ("Lux is visual first"); in short:

- **Look while you code.** Anyone changing what the Display paints runs `uv run --extra display python -m tools.demo_stack start` from the branch's own worktree, shows the scene an agent would really send (realistic data, no hand-set `frame_size`), takes `demo_stack screenshot`, and reads the PNG after every change — before any gate.
- **Judge as a user.** Clipped text, empty space, see-through or overlapping frames, wrong sizes, misalignment: any of these blocks the work. Green gates never excuse a visible defect.
- **Right code.** Only a screenshot of the branch's own build counts — never the operator's display running some other build.
- **Gates after looks**, then screenshots embedded in the PR. Edge cases a user would never see do not block. At most three review rounds per PR, at most three units in flight — inside lux this cap overrides the workspace's wider concurrency allowance.
- **The leader drives every demo and interaction.** The operator does no hands-on checks, and the operator's display is never a test bed; it is updated from `main` after merges.

### What good testing means in this project

Lux's biggest testing gap is automated checking of the rendering layer. `display/render_loop.py` is large and has no automated visual regression tests — correctness is verified by reading demo-stack screenshots, as above. This means:

- **Protocol tests are the primary safety net.** Every element kind must have tests that verify serialization roundtrips (build → serialize → deserialize → compare). Protocol changes without tests are unshippable.
- **Scene tests verify composition.** Multiple elements in a scene, tab switching, window management, detail panels — these must be tested at the scene level even though visual rendering is checked only by demo-stack screenshots, not automated tests.
- **Further decomposing `display/render_loop.py` is prerequisite for meaningful render tests.** Until it is split into testable units, the rendering layer remains undertested. Every change that includes extraction improves the testability of the codebase.

### Key relationships

- **Vox** (`../vox/`) — audio counterpart; follows the same plugin/release patterns
- **claude-plugins** (`../claude-plugins/`) — marketplace catalog entry

## Formal Verification (z-spec)

Some defects are not fixable by writing another test. When a change involves
**concurrency, a lock discipline, a stateful protocol, or a safety-critical
state machine**, model-checking finds in one pass what empirical testing chases
across many rounds. DES-038 records the case that set this rule: review rounds
on the display singleton lifecycle kept surfacing new interleavings, one ProB
model check verified all five invariants and deadlock-freedom exhaustively, and
the coverage audit showed the "passing" tests exercised a monkeypatched premise,
not the real mechanism.

**z-spec is REQUIRED — not optional — for a change in any of these classes:**

- **Concurrency / interleaving.** Multiple processes or threads contending for a
  shared resource (sockets, files, locks): spawn/reap/cleanup lifecycles, the
  Hub/Display dispatch path, connection registries. If two agents can interleave
  on shared state, model-check the interleaving.
- **Lock disciplines.** Any change that introduces or alters a lock, especially
  more than one. Deadlock-freedom must be **proven**, not assumed — encode the
  acquisition order and run the ProB deadlock check.
- **Stateful protocols / lifecycle state machines.** Anything with a safety
  invariant of the form "at most one X", "never X while Y", "operations must
  follow order Z", or a defined set of states and transitions.
- **The recurrence signal (the hard rule).** The MOMENT the *same class* of
  defect recurs across **two or more** fix/review rounds — stop. Do not open a
  third empirical round. Formalize the state machine and model-check it.
  Recurrence means the problem is a state-space problem, and the state space is
  finite and checkable.

**The workflow (the z-spec plugin skills):**

1. `z-spec:code2model` — model the stateful entity as a Z spec (flat state
   schema, operations, invariants; bounded carrier, single `Init` for ProB).
2. `z-spec:check` — `fuzz` type-check; must be clean.
3. `z-spec:test` / probcli `-model_check` — model-check **every** invariant AND
   the deadlock check over a bounded carrier (setsize 2–3 usually exhibits the
   races). **This is the merge gate** for the change — "provably no interleaving
   violates it", not "the flaky test passed 50 times".
4. **Fidelity check (mandatory).** The model must reproduce the *known* defect
   when the fix is removed (drop the lock → ProB returns the exact bad
   interleaving). A model that cannot reproduce the bug it guards against is too
   abstract to trust — refine it until it can, then show the fixed design has no
   such trace.
5. `z-spec:partition` + `z-spec:audit` — derive the test partitions from the
   spec and audit which our tests actually cover. Fill every gap. A passing test
   that stubs the mechanism is a gap, not coverage.
6. Commit the spec (`docs/<name>.tex`) as a **regression artifact**; re-run
   `fuzz` + the model-check whenever the modeled code changes.

Purely sequential logic, single-element rendering, a data-format tweak do **not**
need z-spec — a roundtrip or scene test suffices. z-spec is for the
interleaving/state-machine class, where testing samples and model-checking
proves. Reference model: `docs/specs/display_lifecycle.tex` +
`docs/specs/display_lifecycle_coverage.md`. Toolchain: `/z-spec:setup` installs fuzz +
probcli.

## Ethos & Delegation

Identity: `agent: claude` per `.punt-labs/ethos.yaml`. The registry at `.punt-labs/ethos/` is **vendored** (not a submodule) and holds only lux's roster — 15 members on the `lux` team (`teams/lux.yaml`): the operator, the COO and 13 specialists — plus the `opencode` identity for OpenCode sessions, not the org's full engineering roster. Upstream changes to `punt-labs/team` don't propagate; a real org-standard change worth pulling in gets deliberately synced by copying the specific files. Persona tuning for lux (e.g. rmh's tool list) lives here and never leaks to other repos.

All code delegation uses ethos missions. Every non-trivial delegation has two phases: (1) **design mission** — describes problem, constraints, and invariants but does NOT prescribe a write set; (2) **implementation mission** — uses the write set produced by the design phase. The design mission's output IS the write set — the specialist decides what to create, split, or extract.

The COO must not read implementation files before writing the design spec. "Add a handler to `display/render_loop.py` at line 923" is a predetermined write set that prevents the specialist from making design decisions. "Add a query operation that returns display metadata — the codebase has a generic query infrastructure, the implementation must follow code quality standards" gives the specialist latitude to decompose and restructure. A write set predetermined to existing files makes those files grow, because the specialist cannot extract; `display/render_loop.py` is over its size target for that reason.

### Why these pairings

Lux spans two domains that require distinct expertise: (1) **visual/UX** — element design, layout, theming, interaction — designed by `dna` and reviewed by `edt`; (2) **wire/model/infrastructure** — JSON element types, Unix-socket IPC, scene management, MCP tools — written by `rmh` (Python) and `mdm` (CLI, MCP tools), with `djb` reviewing the IPC trust boundary. The protocol is the contract between these domains. A new element kind therefore draws on both: in its `standard` pipeline, `dna` and `edt` take the design stage, and `rmh` and `gvr` take the implement stage.

| Task type | Worker | Evaluator |
|-----------|--------|-----------|
| New element kind — design | `dna` (Norman) | `edt` (Tufte) |
| Visual / layout / theming change | `dna` | `edt` |
| New element kind — implementation | `rmh` (Hettinger) | `gvr` (van Rossum) |
| Python implementation (rendering, IPC, scenes) | `rmh` | `gvr` |
| Protocol amendment (JSON patch, Unix-socket schema) | `rmh` | `gvr` |
| Security-sensitive Python (socket auth, IPC trust boundary) | `rmh` | `djb` (Bernstein) |
| GPU, frame-rate and latency-sensitive code | `rmh` | `kpz` (Karpathy) |
| Cryptography (keys, signing, credential protection) | `bcs` (Schneier) | `djb` |
| CLI (`lux …` commands, plugin shell) | `mdm` (McIlroy) | `rop` (Pike) |
| MCP tools (`scene_show`, `scene_update`, `scene_clear`, etc.) | `mdm` | `rop` |
| Z specifications and model checks | `jms` (Spivey) | `jra` (Abrial) |
| Release / packaging / hybrid plugin pipeline | `adb` (Lovelace) | `gvr` |
| Manual QA and test framework development | `gstack-qa` | `gvr` |

- **An evaluator runs on a higher model tier than its worker** (sonnet < opus < fable). `gvr`, `rop`, `edt`, `djb` and `jra` review only and hold no `Write` or `Edit` tool. `kpz` sets performance budgets and writes benchmarks; `rmh` writes the production fix.
- **Developers write their own tests.** `gstack-qa` drives features by hand on the demo stack and builds fixtures and harnesses. It reports a coverage gap to the developer who owns the code.
- **Regenerate agent files from a standalone clone or the main checkout, not a linked worktree.** In a linked worktree, `ethos enable --agents-only` and `ethos doctor` read the main checkout's team, so they report success without applying the worktree's changes.

### Pipeline selection

Use `standard` pipeline (design → implement → test → review) for new elements, protocol changes, or any work touching the JSON wire format. Use `quick` (implement → review) only for documented bugfixes inside an existing element that don't change the protocol. Review-cycle fix rounds (Qodo findings) use bare `Agent()`, not missions. Treat the JSON protocol as the API — any change demands an evaluator distinct from the worker.

## Issue Tracking

Linear is the sole tracker of record for lux: the Punt Labs team, issues
labelled `repo:lux`, listed in the shared `lux` view.

Create, claim (In Progress), finish (Done) and cancel issues in Linear, with
the `repo:lux` label plus a type label (`Bug`, `Feature`, `Improvement`,
`Epic`). Epics are Linear projects.

## Session Queue

When working a batch of issues in a session, create corresponding `Task`
entries via `TaskCreate` for the session subset. Linear is the durable
cross-session tracker of record; the task list is the session-visible workqueue
you can monitor in real-time in the Claude Code UI.

Workflow:

1. Pick a realistic batch of open, unblocked `repo:lux` issues in Linear.
2. Set each issue in the batch to In Progress in Linear.
3. `TaskCreate` one entry per claimed issue with the issue ID in the title.
4. Work through them in order. Mark the issue Done in Linear when done, and
   mark the Task complete immediately after.
5. Uncompleted tasks at session end carry over as open Linear issues — no extra
   cleanup needed.

Do not use `TaskCreate` for work that spans multiple sessions. Linear is the
record; tasks are the display.

## Development Loop

The loops are specified once, in [`docs/WORKFLOW.md`](docs/WORKFLOW.md) —
imported above, so always in context. It is the only specification of the
three levels (backlog, PR, mission), the review-agent selection, the demo
gate, and the merge gate. Do not restate loop rules here.

PR review follows punt-kit/standards/pr-review.md: local review (Qodo's `start-pre-pr-review` on the Qodo MCP server, never the `qodo` CLI, + silent-failure-hunter + code-reviewer) before the PR, then Qodo once at open. Local and remote rounds together are at most three per PR. There is no other reviewer.

Three lux-specific operational facts the loops rely on:

- **The demo stack is where branch code is seen** — `uv run --extra display
  python -m tools.demo_stack start|status|show <scene-id> <elements.json>|inspect|scenes|events|click|click-element|key|screenshot <png>|stop`, run from
  the branch's worktree, gives an isolated Hub and Display on their own Xvfb
  display. Workers and the leader use it while coding and at the demo.
- **The leader updates the operator's installed Lux from `main` after a
  merge** — `make restart` (rebuilds, installs, and restarts the Hub,
  Display, and terminal daemon) when the terminal wire or snapshot version
  changed; otherwise `make reload && lux display restart`. Both keep terminal
  sessions open, except that `make restart` ends them when the running daemon
  is too old to hand over (ADR-0011). Neither is ever how a branch is tested.
- **Docs-only changes have no entry point to run**; markdownlint plus a
  read-through is their verification at the demo gate. Markdown under
  `plugin/` is behavior, not docs, and is demoed (`demo_exempt` in
  `docs/WORKFLOW.md`).

## Release

Use `/punt:auto release [version=X.Y.Z]`. Lux is a CLI + Plugin Hybrid — releases publish to both PyPI (`punt-lux`) and the marketplace. Dev plugin testing: `claude --plugin-dir plugin` loads `lux-dev` alongside prod — the argument is the plugin root, which is `plugin/`, not the repo root.

**Workspace version step:** in release Phase 2, immediately after the root version bump and before the lock refresh, run `make sync-workspace-version`. It mirrors the root version into `punt-lux-client`, `punt-service` and the root's exact dependency pins; include all three manifests and `uv.lock` in the release commit. Build with `uv build --all-packages`. `tests/test_workspace.py` rejects drift. See `docs/workspace.md`.

**Trusted Publishers:** all workspace packages use `testpypi` on TestPyPI and
`release` on PyPI. See [workspace releases](docs/workspace.md#release-versions)
for publish order and partial-release recovery.

**The shippable plugin lives in `plugin/`.** `plugin/.claude-plugin/`, `plugin/commands/`, `plugin/hooks/`, and `plugin/skills/` are the only directories a marketplace install fetches: the catalog entry uses Claude Code's `git-subdir` source (`"path": "plugin"`), which is a blobless partial clone plus a cone sparse-checkout. Nothing outside `plugin/` may be referenced from inside it, and `${CLAUDE_PLUGIN_ROOT}` resolves to `plugin/`. The wheel ships `src/punt_lux` only (`uv_build`), so no plugin file is packaged.

Release scripts: `scripts/release-plugin.sh` (swap `lux-dev` → `lux`), `scripts/restore-dev-plugin.sh` (restore dev state after tag).

**Clean tree:** `.gitignore` must cover all transient files (`.coverage`, `*.ini`, `demos/`, `__pycache__/`, LaTeX artifacts) — `punt release run` checks for a clean working tree.

## Key Documents

**Read before writing code** (linked from [Mandatory Reading](#mandatory-reading)):

- [`docs/architecture/target/target.md`](docs/architecture/target/target.md) — **start here**; canonical design target. On any conflict, this wins.
- [`docs/README.md`](docs/README.md) — docs map: every document, grouped by class (guide, reference, architecture, formal specification, standard, ADR, concept).
- [`docs/standards/python-oo.md`](docs/standards/python-oo.md) — mandatory OO implementation standard and ratchet policy; [`docs/standards/python-oo-scorecard.md`](docs/standards/python-oo-scorecard.md) records how far the code meets it.

**Target architecture:**

- [`docs/architecture/target/topology.md`](docs/architecture/target/topology.md) — process topology target.
- [`docs/architecture/target/ui-model.md`](docs/architecture/target/ui-model.md) — authoritative UI model target.
- [`docs/architecture/target/element-contract.md`](docs/architecture/target/element-contract.md) — the Element-ABC contract every element kind satisfies.
- [`docs/architecture/target/introspection-api.md`](docs/architecture/target/introspection-api.md) — introspection and control operations.

**Decisions, specs, product:**

- [`DESIGN.md`](DESIGN.md) — ADR log (over 100 entries, appended in order; terminal ADRs are under [`docs/adr/`](docs/adr/README.md)). **Consult it before proposing any design** — a design mission, a design review, or a naming/UX/architecture suggestion made directly to the operator. The ADR headings are the index: `grep '^## DES-' DESIGN.md`, pick every heading that touches the topic, read those entries in full, and cite the ones you built on (or supersede) in the proposal. A proposal that cites no ADR on a topic the log covers has skipped this step. Do not read the file start to finish; do not re-litigate a settled decision without new evidence. Append new ADRs at the end; do not reorganize existing ones.
- [`docs/specs/display_lifecycle.tex`](docs/specs/display_lifecycle.tex) → [`docs/specs/display_lifecycle.pdf`](docs/specs/display_lifecycle.pdf) — the ProB-verified display-singleton lifecycle spec (DES-037/038); partition [coverage](docs/specs/display_lifecycle_coverage.md). Keep the PDF in sync with the `.tex` (rebuild + commit together).
- [`prfaq.tex`](prfaq.tex) → [`prfaq.pdf`](prfaq.pdf) — the Working Backwards PR/FAQ (product direction, hypothesis stage). Update when the change shifts product direction.
- [`CHANGELOG.md`](CHANGELOG.md) — release history; add entries under `## [Unreleased]`.
- [`README.md`](README.md) — user-facing overview; update when user-facing behavior changes.

**Current architecture — NOT the target:**

- [`docs/architecture/system.tex`](docs/architecture/system.tex) → [`docs/architecture/system.pdf`](docs/architecture/system.pdf) — what the code does today, not the design target. Aligns to `target.md` on any conflict.

Do **not** use [`docs/concepts/*`](docs/concepts/) to guide implementation. Those
are alternative concepts, not approved plans, and not under active development.
@.punt-labs/beadle/CLAUDE.md
@.punt-labs/ethos/CLAUDE.md
@.punt-labs/quarry/CLAUDE.md
@.punt-labs/z-spec/CLAUDE.md
