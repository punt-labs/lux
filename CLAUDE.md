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
- **MCP server**: `luxd` serves streamable HTTP at `/mcp`; the plugin's tools connect directly. Each Claude Code session with the plugin also runs `mcp-proxy` for notices, which wake it when it was started with the Lux channel (DES-162)
- **Python**: 3.13+, managed with `uv`

## Mandatory Reading

[`docs/WORKFLOW.md`](docs/WORKFLOW.md) is `@`-imported, so it is in context
every session. It specifies the development loops for lux; do not restate loop
rules here.

@docs/WORKFLOW.md

The documents below are linked, not imported. Open the one the task needs:

| Read | When |
|------|------|
| [`target.md`](docs/architecture/target/target.md) | Before any architecture decision or design proposal. On any design conflict, it wins |
| [`topology.md`](docs/architecture/target/topology.md), [`ui-model.md`](docs/architecture/target/ui-model.md), [`element-contract.md`](docs/architecture/target/element-contract.md), [`introspection-api.md`](docs/architecture/target/introspection-api.md) | Processes, the UI model, the contract every element kind satisfies, introspection operations |
| [`overview.md`](docs/architecture/overview.md) | Before changing code: rendering model, handler dispatch, tiers, the package and module table, the v1/v2 vision |
| [`system.tex`](docs/architecture/system.tex) ([pdf](docs/architecture/system.pdf)) | What the code does today. It is not the target |
| [`DESIGN.md`](DESIGN.md) | Before proposing any design, naming, UX or architecture change (rule below) |
| [`python-oo.md`](docs/standards/python-oo.md) | Before writing Python; [`python-oo-scorecard.md`](docs/standards/python-oo-scorecard.md) records how far the code meets it |
| [`oo-ratchet.md`](docs/standards/oo-ratchet.md) | Before committing Python, and when a ratchet check fails |
| [`formal-verification.md`](docs/formal-verification.md) | When a change is in a class listed under Formal Verification |
| [`releasing.md`](docs/releasing.md) | Before a release or a change to `plugin/` packaging |
| [`docs/README.md`](docs/README.md) | To find any other document, or when two seem to disagree |
| [`prfaq.tex`](prfaq.tex) ([pdf](prfaq.pdf)) | Product direction. Update it when a change shifts that direction |

The org standards in the `punt-kit` sibling repo
([`python.md`](https://github.com/punt-labs/punt-kit/blob/main/standards/python.md),
[`oo.md`](https://github.com/punt-labs/punt-kit/blob/main/standards/oo.md),
[`architecture.md`](https://github.com/punt-labs/punt-kit/blob/main/standards/architecture.md)) are carried by the
`.claude/rules/python-*.md` files, which load when an agent touches a `.py`
file. Open the full standard when a rule does not settle the question.

**Consult the ADR log before any design.** The headings in `DESIGN.md` are the
index: `grep '^## DES-' DESIGN.md`, read every matching entry in full, and cite
the ones you built on or supersede. A proposal that cites no ADR on a topic the
log covers has skipped this step. Do not re-litigate a settled decision without
new evidence. Do not read the file start to finish. Append new ADRs at the end; do
not reorganize existing ones.
Terminal ADRs are under [`docs/adr/`](docs/adr/README.md).

**Keep these current with the change:** [`CHANGELOG.md`](CHANGELOG.md) under
`## [Unreleased]`, [`README.md`](README.md) when user-facing behavior changes,
and any PDF whose `.tex` you edit (rebuild and commit both).

Do **not** use [`docs/concepts/*`](docs/concepts/) to guide implementation:
those are alternative concepts, not approved plans.

## Architecture

- **Current behavior is not the target.** Do not build on an existing structure
  just because it is in the tree. Align new work with `target.md`.
- **The Hub owns everything; the Display renders a copy.** The Hub
  (`luxd-hub`) holds every scene, menu and session and runs the real handlers.
  The Display (`luxd-display`) wraps handlers and sends interactions back to
  the Hub. They are separate processes and may be on separate machines.
- **UI state crosses the Hub/Display boundary; render calls do not.** ImGui
  calls stay in the Display. MCP tools, REST and the CLI talk to the Hub, never
  to the Display.
- **The JSON protocol is the API.** A change to `wire/model/` is a contract
  change for every consumer. A change to `display/` affects only the Display
  process.
- **One import path per symbol.** No alias module re-exports a symbol under a
  second path. Shared types belong in `wire/model`, not in the Hub.
- **A Display on a different protocol version must be restarted** before it
  accepts scenes.
- **Scope.** v1 is the data-display core plus asking the user a question and
  getting the answer. New element kinds are v2 work (the `v2` Linear label) and
  do not block v1. Lux applets are in scope (DES-063). Applications running
  inside the Display process, and code execution there, are not.

## Logging

The CLI, Hub (including HTTP MCP), Display, terminal daemon, Python hook
dispatcher, and detached helpers all share the private, rotating
`~/.punt-labs/lux/logs/lux.log` sink. Filter by logger name to distinguish
subsystems. Use the entry-point adapter in `logging_config.py`; libraries
declare module loggers and do not configure sinks. The default durable
level is INFO; set `LUX_LOG_LEVEL=DEBUG` in a process's environment for
more detail. Keep diagnostics free of credentials, content and private
identifiers; final-record redaction is defense in depth.

Hub operation and Display first-paint durations, and terminal attach, reply and
pause timings and counts, are separate typed usage telemetry in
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

### The ratchet

`make check-oo` (part of `make check`) passes only if no OO metric regressed on
touched files and at least one improved, unless every touched file already meets
every target.

- Make a real, medium-scale improvement to each module you touch. One trivial
  change that clears the bar is a failure of the mechanism.
- Never hold back or split out an improvement to keep a PR "pure".
- After all checks pass, run `make update-oo` and commit
  `.punt-labs/oo-ratchet/oo-baseline.json` and `oo-audit.jsonl` with the code.
- Never edit a baseline by hand, suppress `check-oo`, or argue that a
  regression is acceptable. Improve the code until it passes.

The reasons, the tooling and the other targets (`make report`, `make metrics`,
`make coverage`) are in [`oo-ratchet.md`](docs/standards/oo-ratchet.md).

### Gates and reviews

**Org standards override review tools.** Qodo is advisory. When a review suggestion conflicts with rules in `.claude/rules/python-*.md`, the rules win. Read the rules before accepting a reviewer's suggestion. PY-CC-1 (`__new__` as constructor) is the most common conflict.

**Verify outputs, not just metrics.** After writing a file, open it and read the content. `make check` passing does not mean the feature works — it means the code compiles and tests pass. Those are necessary but not sufficient.

- **Read `Makefile` before code changes.** Do this early in every coding session in Lux. Do not guess what the repo’s gates are, do not assume another repo’s workflow applies here, and do not substitute ad-hoc `pytest`, `ruff`, or `mypy` commands for the repo-defined workflow until you have read the Make targets.
- **Run the full quality gate on every code change.** In Lux that means `make check`. Focused commands are fine while iterating, but you are not done, and you must not report a code change as complete, until `make check` passes. If `make check` fails anywhere, fix the failure or explicitly report the remaining blocker.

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

### What good testing means in this project

Lux's biggest testing gap is automated checking of the rendering layer. `display/render_loop.py` is large and has no automated visual regression tests — correctness is verified by reading demo-stack screenshots ("Lux is visual first" in `docs/WORKFLOW.md`). This means:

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

The model check is the merge gate for such a change. The steps, including the
mandatory check that the model reproduces the known defect when the fix is
removed, are in [`formal-verification.md`](docs/formal-verification.md).

Purely sequential logic, single-element rendering and data-format tweaks do
**not** need z-spec; a roundtrip or scene test suffices.

## Ethos & Delegation

Identity: `agent: claude` per `.punt-labs/ethos.yaml`. The registry at `.punt-labs/ethos/` is **vendored** (not a submodule) and holds only lux's roster — 15 members on the `lux` team (`teams/lux.yaml`): the operator, the COO and 13 specialists — plus the `opencode` identity for OpenCode sessions, not the org's full engineering roster. Upstream changes to `punt-labs/team` don't propagate; a real org-standard change worth pulling in gets deliberately synced by copying the specific files. Persona tuning for lux (e.g. rmh's tool list) lives here and never leaks to other repos.

All code delegation uses ethos missions. Every non-trivial delegation has two phases: (1) **design mission** — describes problem, constraints, and invariants but does NOT prescribe a write set; (2) **implementation mission** — uses the write set produced by the design phase. The design mission's output IS the write set — the specialist decides what to create, split, or extract.

The COO must not read implementation files before writing the design spec. "Add a handler to `display/render_loop.py` at line 923" is a predetermined write set that prevents the specialist from making design decisions. "Add a query operation that returns display metadata — the codebase has a generic query infrastructure, the implementation must follow code quality standards" gives the specialist latitude to decompose and restructure. A write set predetermined to existing files makes those files grow, because the specialist cannot extract; `display/render_loop.py` is over its size target for that reason.

### Why these pairings

Lux spans two domains that require distinct expertise: (1) **visual/UX** — element design, layout, theming, interaction — designed by `dna` and reviewed by `edt`; (2) **wire/model/infrastructure** — JSON element types, Unix-socket IPC, scene management, MCP tools — written by `rmh` (Python) and `mdm` (CLI, MCP tools), with `djb` reviewing the IPC trust boundary. The protocol is the contract between these domains. A new element kind therefore draws on both. In its `design` pipeline, `dna` designs and revises, `edt` critiques, the operator rules at `decide`, and the leader runs `land` and `tracker`. In the `build` pipeline that follows, `rmh` takes `implement` and `fix`, `gvr` takes `review`, and the leader runs `open`, `demo`, `pr` and `land`.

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

Use `design`, then `build`, for new elements, protocol changes, or any work touching the JSON wire format. Use `build` alone only when the change is settled and leaves the protocol alone, such as a documented bugfix inside an existing element. Use `prototype` first when how an element should look is undecided and the operator must see it to rule. Use `diagnose` for a bug whose cause is unknown. Two pipelines are lux's own: `visual` for a fault in what the Display paints, and `prove` for a mechanism that throwaway code must prove before it is designed and built. Start one with the ethos `pipeline` MCP tool, or `ethos pipeline start <name>`. Review-cycle fix rounds (Qodo findings) use bare `Agent()`, not missions. Treat the JSON protocol as the API — any change demands an evaluator distinct from the worker.

## Issue Tracking

Linear is the sole tracker of record for lux: the Punt Labs team, issues
labelled `repo:lux`, listed in the shared `lux` view.

Create, claim (In Progress), finish (Done) and cancel issues in Linear, with
the `repo:lux` label plus a type label (`Bug`, `Feature`, `Improvement`,
`Epic`). Epics are Linear projects.

For a batch worked in one session, claim each issue in Linear and create one
`TaskCreate` entry per claimed issue, with the issue ID in its title. Mark the
issue Done, then the task complete. Never use `TaskCreate` for work that spans
sessions: Linear is the record, tasks are the display.

## Release

Use `/punt:auto release [version=X.Y.Z]`, after reading
[`releasing.md`](docs/releasing.md). Nothing outside `plugin/` may be referenced
from inside it: a marketplace install fetches only that directory.

@.punt-labs/beadle/CLAUDE.md
@.punt-labs/ethos/CLAUDE.md
@.punt-labs/quarry/CLAUDE.md
@.punt-labs/z-spec/CLAUDE.md
