# Tests

## Pyramid

| Tier | Marker | Runs in CI | Command | What it covers |
|------|--------|------------|---------|----------------|
| 1 — Unit | *(none)* | yes | `make test` | Protocol serialization, scene management, element builders, widget state, display client |
| 2 — Integration | `@pytest.mark.integration` | yes (blocking) | `make test-integration` | Socket IPC, cross-component state, multi-element scenes, the tests/e2e/ business-event-loop harness |
| 3 — E2E | `@pytest.mark.e2e` | yes (macOS job, `e2e and not gui`) | `make test-e2e` | CLI args, process lifecycle, the launchd install path, wire protocol end-to-end; no test opens its own window |
| 3 — E2E, window | `@pytest.mark.e2e` and `@pytest.mark.gui` | no | `make test-e2e-gui` | Tests that spawn a real ImGui window |
| 4 — Visual | manual | no | `demo_stack screenshot`, read the PNG | ImGui rendering correctness — needs the demo stack running from the branch's worktree, read back from the capture |
| Slow — Timing | `@pytest.mark.slow` | yes (non-blocking) | `make test-slow` | Latency/frame-budget smokes whose absolute wall-clock bound tracks machine load |

`make test` runs tier 1 (unit) only. The default `addopts` marker filter in
`pyproject.toml` is `-m 'not slow and not integration and not e2e'`, so tier 2
(integration, via `make test-integration`), tier 3, tier 4, and the slow class
are all opt-in — a machine-sensitive timing assertion can never fail the serial
gate.

CI runs tiers 1, 2 and 3 as separate jobs in `.github/workflows/test.yml`. The
`test` job runs the unit gate; the `integration` job runs `make test-integration`
as a **blocking** check on the same `ubuntu-latest` runner. The target runs
`pytest -m integration` in two processes: `tests/pty` first, then everything
else (`--ignore=tests/pty`), including the tests/e2e/ business-event-loop
harness. Either failure fails the target. Keep PTY forks separate from the
native threads started by Hub WebSocket tests.

The `test-macos` and `integration-macos` jobs run the same two suites on a macOS
runner, so a failure that happens only on a Mac shows on the pull request.
Tests that need Linux (the demo stack, `/proc`, systemd) skip there.

The `e2e-macos` job runs `make install` before `make test-e2e` on a macOS
runner, where the real launchd install path exists. The test target itself
invokes pytest directly. The slow class runs
in its own `slow` job (`pytest -m slow`, in two parallel parts) marked `continue-on-error: true`, so a
timing hiccup on a loaded runner shows in the run but the job is
**non-gating in CI** and kept **non-required in branch protection**. The default `addopts` filter is
untouched; each job overrides the marker with `-m`, exactly as the Make targets do
locally.

## Running tests

```bash
make test                                           # tier 1 (unit), standard gate
make test-integration                               # tier 2 only
make test-e2e                                       # tier 3 without gui tests
make test-e2e-gui                                   # tier 3 tests that open a real window
make test-slow                                      # slow / timing-sensitive class only
make coverage                                       # tier 1 with HTML report in htmlcov/
uv run --extra display pytest tests/test_foo.py -v  # single file, targeted
```

All targets use `--extra display` because the test suite imports display
modules for state-machine testing even when no GPU is present.

## The slow / timing-sensitive class

A test that asserts an absolute wall-clock bound — a frame-budget ceiling, a
latency threshold, a "completes within N seconds" guard — measures the machine,
not the code. Scheduler preemption, CPU frequency scaling, GC pauses, and noisy
CI neighbors move wall-clock far more than an algorithmic change does. Such an
assertion fails deterministically under load with no regression behind it.

These tests carry `@pytest.mark.slow` and live outside the default serial gate.
The `addopts` marker filter in `pyproject.toml` excludes `slow`, so `make test`
and `make check` never run them; they run in isolation via `make test-slow`.

**What belongs here:** timing-, latency-, or concurrency-sensitive assertions
whose result tracks whole-machine state rather than the code under test.
Frame-budget smokes are the canonical case — keep the budget loose (far above the measured cost) so the guard catches only a
catastrophic blow-up (an infinite loop, accidental per-element I/O, O(n^2) work)
without flaking under load. A loose budget is not a 10x regression guard: a 10x
slowdown still passes, and tightening toward 10x reintroduces the load
sensitivity the loose bound exists to avoid.

**What does not:** an absolute wall-clock bound must never sit in the default
serial gate. If a probe or handler is "fast" because of a design property
(connect-success alone resolves liveness, an EOF short-circuits a read), assert
that property directly — the returned state, the observed outcome — not the
elapsed time. Behavior assertions are stable; wall-clock bounds are not.

## Writing tests

Kernel implementation tests mirror `kernel/` under `tests/kernel/`; Hub
transport and session tests live under `tests/hub/`, and hook CLI tests under
`tests/cli/`. Terminal service and enablement tests belong in `tests/service/`,
not `tests/pty/`. `tests/test_root_module_moves.py` uses `tests/fresh_imports.py`
to import every package-owned module at its path, reject each retired path,
assert the `punt_lux` namespace root holds no Python modules, and isolate
commands and lifecycle from daemon imports. `tests/root_module_moves.py` holds
that module inventory. Display entry-point tests cover the renderer under
`tests/display/`; foreground launch tests cover exec, missing extras,
empty/default options and errors under `tests/service/`.

Shared model tests mirror `wire/model/` under `tests/wire/model/`; Hub tests
mirror `hub/` under `tests/hub/`. PTY execution tests mirror `pty/` under
`tests/pty/`, including process-group tests; stream contract tests mirror
`wire/stream/` under `tests/wire/stream/`. Each package's `test_imports.py`
imports its modules in fresh interpreters and rejects its retired package path.
Client SDK tests mirror `client/` under `tests/client/`, including the
WebSocket and HTTP contract tests. Identity headers, client identity and applet-name
tests belong in `tests/wire/model/`. Public operation model tests mirror
`wire/operations/` under `tests/wire/operations/`. `tests/test_package_isolation.py`
uses the shared fresh-interpreter helper to reject retired contract paths and
prove root/client/service imports load no Hub, commands, operations facade,
Display or PTY modules. `tests/client/test_imports.py` imports every
SDK module in a fresh interpreter with blocking DNS forbidden and verifies that
the retired root SDK and Hub identity module paths have no aliases.
`tests/hub/test_imports.py` imports every Hub module in a fresh interpreter
with blocking DNS forbidden.
`tests/wire/model/test_imports.py` imports each model module in a fresh
interpreter. `tests/test_no_pickle_import.py` fails if any module under `src/`
or `packages/` imports a pickle module (DES-111).

**Protocol tests are the primary safety net.** Every element kind must
have a test that verifies the serialization roundtrip: build → serialize →
deserialize → compare. Protocol changes without roundtrip tests are
unshippable. This is Level 1 of the [Round-trip test
procedure](#round-trip-test-procedure) below — the full acceptance gate runs
Levels 1–5 against the real boundary, never a stub.

**Scene tests verify composition.** Multi-element scenes, tab switching,
window management, and detail panels must be tested at the scene level
even though visual correctness is verified at Level 6 from the screenshot.

**Test the failure path.** Every public function should have at least one
test for invalid input, one for a missing/unavailable dependency, and one
for a boundary condition. Happy-path-only tests are incomplete.

**Coverage increases with every change.** When you touch a file, its test
coverage must not decrease. New functions get tests; bug fixes get
regression tests.

## Round-trip test procedure

Every element kind must survive the full round trip — agent → wire → Hub →
Display → (interaction) → Hub — verified at each level. This is the **acceptance
gate**: an element kind is not accepted until every level passes and Level 6 is
confirmed from the screenshot (and, for an element that takes input, from an
interaction the leader drives on the demo stack). Levels 1–2 are pure
serialization roundtrips (unit tests, no process boundary); Levels 3–5 exercise
the **real** Hub/Display boundary and must never stub it. The levels build on
each other; run every level each cycle. A green Level 1 over a stubbed Level 4
proves nothing about the Hub/Display boundary.

### Level 1 — Serialization roundtrip (unit, `make test`)

Build the element → `to_dict` → `from_dict` → assert equal. This exercises the
element's JSON codec (`<kind>_codec.py`). Every kind has one; a protocol change
without it is unshippable.

### Self-validation (every kind)

Every element kind must have tests for its `validate()` contract (DES-039).
At minimum:

- **valid input** → `validate()` returns `()` and the element renders;
- **malformed input** → the component-appropriate error is returned and the
  tree is NOT rendered — drive it through `show()` and assert the client is
  never called (`client.show.assert_not_called()`);
- **nested malformed input** → a bad element inside a composite is collected by
  the walk across the hierarchy — assert via `show()` with the element nested
  in every child-bearing container, not just `group`.

Boundary cases count: a table validates ragged rows, non-scalar cells, and
non-list `columns`/`rows` (a present-but-`null` field decodes to `None` and
must report, not crash); a tree validates non-mapping and label-less nodes. A
structural guard test must fail if a new container kind omits `child_elements()`
so nested elements can never silently skip the walk. An element kind is not
"self-validating" — the acceptance gate — until these pass.

### Level 2 — Wire roundtrip (unit/integration)

The Hub→Display wire is the `SceneMessage` codec (`wire/model/messages/scene.py`,
which delegates to `SceneCodec` in `scene_codec.py`): each element crosses as
its per-kind JSON, and the scene carries the `remote_handlers` table (DES-111).
Build a scene containing the element → serialize the scene message →
deserialize → assert the element compares equal. This tests a **different
codec** from Level 1: the scene codec walks the element tree and the handler
table, so a kind that passes Level 1 can still lose a field or a handler at
Level 2. Both must pass.

### Level 3 — Hub/Display crossing (integration)

Install the element into `HubDisplay` (the authoritative Hub store, `hub/`)
→ push to the Display → assert the Display holds an equal replica. Use the real
domain objects, not a stub. This proves UI state crosses the process boundary
intact.

### Level 4 — Interaction roundtrip / D21 (integration, interactive kinds only)

For kinds that fire events (button, checkbox, dialog, and every other input kind), drive the
**full leg** end to end: Display-side `fire(event)` → the wrapped handler emits a
`RemoteEventHandlerInvocation` over the **real socket** → the Hub resolves the
element and fires the real handler **once** on its authoritative copy → the Hub
re-pushes the updated scene. The test **must not** hand-construct the invocation
or `MagicMock` the client — that stubs the exact boundary the round trip exists to
prove. Assert: the handler ran exactly once, on the Hub's copy, and the re-push
reflects the mutation.

**The standing gate for this level is the business-event-loop harness**
(`tests/e2e/`, `@pytest.mark.integration`). It wires a windowless production
`RenderLoop` to the production Hub dispatch across the shipped
`InMemoryConnection` — the same `Connection` interface `LineSocket` implements —
and proves the full bidirectional loop for a **composed** scene: an injected
interaction crosses the faithful boundary, the real handler runs once on the
Hub's authoritative `HubDisplay` copy, a business event a real subscriber
receives is published, the simulated agent reacts by pushing a change back, and
the re-pushed Display replica reflects it (invariants I1–I6). An interactive
kind is **Level-4 green** when it has a passing `Scenario` in that harness;
adding a kind is one more `Scenario` value, not new assertion code. The
harness injects by firing the replica's own wrapped handler — the exact call
`ButtonRenderer.render` makes on a real click — so the crossed invocation is
byte-identical to a real click's; only the GLFW pixel hit-test is deferred.

### Level 5 — Introspection verification (integration)

Query `scene_inspect` and assert, without looking at pixels, that
`resolved_props` reads back the element's state including defaults. This is how
an element is verified programmatically rather than by eyeballing the window.
`scene_inspect` reads luxd's authoritative `HubDisplay`, not the Display's
replica; to check what the Display holds, use `display_info(part="state")`.

### Level 6 — Live visual confirmation (tier 4, required for rendering)

Start the demo stack from the branch's own worktree (`uv run --extra display
python -m tools.demo_stack start`), show the element with `demo_stack show`,
capture it with `demo_stack screenshot`, and read the PNG back against the
written expectation. Introspection confirms the scene was received; the
screenshot confirms fidelity. Capture the introspection snapshot
(`demo_stack inspect`, `demo_stack events`) with it. For an element that takes
input (a button, a checkbox, a dialog), the leader also drives the interaction
on the demo stack (`demo_stack click`, `click-element`, `key`) and confirms the
result (`interactive(pr)` in `docs/WORKFLOW.md`); an element whose adapter
reads no input (text, image, separator, progress, spinner) needs no
interaction step.

## Conventions

**Markers** — use the standard tier markers:

```python
@pytest.mark.integration
@pytest.mark.e2e
@pytest.mark.slow   # benchmarks with latency assertions
```

**Unix socket paths** — macOS limits socket paths to ~104 characters.
Use `tempfile.mkdtemp(prefix="lux-")` for temporary socket paths, not
pytest's `tmp_path` (which produces long paths that exceed the limit). The
autouse fixtures in `tests/conftest.py` point `TMPDIR` at a per-test directory
that is removed when the test ends, so no test removes its own; a `lux-*`
directory still present when the session ends (made by a module- or
session-scoped fixture) fails the run.

**No skipping without a reason.** `@pytest.mark.skip` and
`@pytest.mark.xfail` must include a `reason=` and the tracker issue for the fix.
Permanent skips are bugs.

**Mirror source structure.** `src/punt_lux/display/replica/scene_replica.py` →
`tests/display/replica/test_scene_replica.py`. Every source module has a
counterpart.

## Characterization tests

The `tests/characterization/` package pins each text-response MCP tool's
output. Every tool exported from `punt_lux.tools.__all__`, plus the
`repo_tools.py` tools, has at least one captured input/response snapshot in
`tests/characterization/snapshots/`. Tools that return a typed model
(`STRUCTURED_TOOLS` in `test_parity.py`) are covered by `tests/operations/`
instead. Replaying the corpus verifies
byte-identical output.

**Run the gate**:

```bash
make snapshot-parity          # replay every snapshot, fail on any drift
make snapshot-record          # rebuild the corpus from build_corpus.py
```

`make snapshot-parity` is also wired into `.github/workflows/test.yml`, so
every PR is gated automatically.

**How the corpus is built**:

- `snapshot.py` — frozen dataclass `Snapshot(tool, inputs, setup, response)`
  with `from_file` / `to_file` / `matches` / `diff` / `describe_mismatch`.
  Comparison is strict string equality; single-line responses diff cleanly.
  `REPO_ROOT_TOKEN` (the literal `<REPO_ROOT>`) stands in for the project
  root in inputs so the corpus is portable across checkouts.
- `exerciser.py` — `ToolExerciser.call(tool, inputs, setup)` invokes a tool
  under a stub configuration that patches `DisplayPaths.is_running`, the
  registered Display ask port (so a stub client answers every tool), and
  `punt_lux.tools.tools.OPERATIONS`. Returns the tool's response or raises `ToolCallError`; no
  `T | None` on the value path (PY-EH-8).
- `build_corpus.py` — every scenario lives in `SCENARIOS`. The build
  canonicalises each setup through JSON-sort-keys before recording so the
  on-disk file and the in-memory replay agree on dict iteration order.
- `test_parity.py` — parametrizes over every JSON file in `snapshots/`,
  asserts `Snapshot.matches(observed)` after running the exerciser. One
  guard test refuses an empty corpus so "I forgot to regenerate" fails
  loud rather than silently passing zero parametrized cases.

**When a tool's behavior intentionally changes**:

1. Edit `build_corpus.py` if the scenario shape needs updating (new inputs,
   different stub setup).
2. Run `make snapshot-record` to regenerate every JSON file.
3. Inspect the diff — every snapshot whose response actually changed should
   be visible in `git diff tests/characterization/snapshots/`. Snapshots
   whose response did NOT change are still rewritten with the same content;
   the diff for those should be empty.
4. Commit the regenerated corpus in the same PR as the production change.

**Manual regression check** (sanity gate the corpus exists at all): change
one byte of a tool's output — for example, edit `"shown:"` to `"SHOWN:"` in
`show()` — and run `make snapshot-parity`. The `show*` snapshots fail with a
unified diff each. Revert the production change; the gate returns to
green. `test_parity.py`'s module docstring shows the exact diff format
reviewers compare against.

**Adding a new tool to the corpus**: append a `Scenario(name=..., tool=...,
inputs=..., setup=...)` to the relevant category in `build_corpus.py`,
then `make snapshot-record` and `make snapshot-parity`. Coverage is
audited by checking that every name in `punt_lux.tools.__all__` and in
`ToolExerciser.repository_tools()`, minus `mcp` and `STRUCTURED_TOOLS`, has at
least one snapshot whose `tool` field matches.

## Visual testing

`display/render_loop.py` and the rendering layer have no pixel-level automated
tests. Correctness is verified two ways:

**Introspection (partial, automatable).** The MCP tools `scene_inspect`,
`scene_ls`, and `display_screenshot` let agents query what the display server
has rendered — scene structure, element tree, and a PNG framebuffer
capture. E2E tests in `test_e2e.py` use introspection to verify that
scenes sent via the protocol appear correctly in the display's state.
This catches protocol-to-renderer wiring bugs without a human in the loop,
though it does not verify pixel-level rendering fidelity.

`display_screenshot` captures the frame painted after the next buffer swap
(`FramebufferCapture`, sized from the live `io.display_framebuffer_scale`),
so an e2e test can read back real pixels, not only the scene tree.

**Live verification (required for rendering fidelity).** When changing
rendering code, start the demo stack from the branch's own worktree, show the
affected element, and read the `demo_stack screenshot` PNG back. The
introspection API confirms the scene was received; the screenshot confirms it
looks right. `display/render_loop.py` has no unit-level render tests, so there
is no substitute for this step.
