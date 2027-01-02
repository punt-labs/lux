# Contributing to Lux

Thank you for contributing to Lux.

## Getting Started

### Prerequisites

- Python 3.13+
- [uv](https://docs.astral.sh/uv/) for dependency management
- Node.js 22.23+ with `npm` and `npx` for plugin checks, Markdown linting, and pyright
- ShellCheck for the portable installer
- Go for the standalone `lux-trust` checks (see [packages/lux-trust/go.mod](packages/lux-trust/go.mod) for the required version)
- Git and Make

### Setup

Clone the repository:

```bash
git clone https://github.com/punt-labs/lux.git
```

Enter it:

```bash
cd lux
```

Install dependencies, including the window renderer (the dev group installs by
default):

```bash
uv sync --extra display
```

### Verify your setup

Run the full quality gate:

```bash
make check
```

It must pass before any commit. See [Quality Gates](#quality-gates).

## Development Workflow

### Branch Discipline

All changes go on feature branches. Never commit directly to `main`.

```bash
git checkout -b feat/short-description main
```

| Prefix | Use |
|--------|-----|
| `feat/` | New features |
| `fix/` | Bug fixes |
| `refactor/` | Code improvements |
| `docs/` | Documentation only |

### Commit Messages

Format: `type(scope): description`

```text
feat(display): add color picker element
fix(protocol): handle missing tooltip field
refactor(server): extract element validation
test(client): add reconnection tests
docs: update element reference
chore: bump imgui-bundle dependency
```

One logical change per commit. Small commits are preferred over large ones.

### Quality Gates

Every commit must pass the single gate:

```bash
make check
```

`make check` is authoritative; the `Makefile` is the source of truth for the
exact chain. `uv sync` installs the pinned dev-only PyPI package
`punt-oo-ratchet` (pinned in `pyproject.toml`), which supplies the OO, coupling and suppression ratchets through the
`oo-ratchet` CLI (no embedded tooling). The gate runs the OO, coupling,
suppression, and layer checks (`make check-oo`, `make check-coupling`,
`make check-suppressions`, and `make check-layers`), plus `make lint`,
`make type`, and `make test`. It also checks the Pi and OpenCode plugins
(`make check-plugins`), runs the native and Textual board tests
(`make check-board`), tests a freshly installed Pi bundle (`make test-pi-installed`),
and runs `make go-lint` and `make go-test` when the `lux-trust` module is present.

The formal model checks are separate: run `make check-models` when a `.tex`
model or its verify script changes. The OO ratchet compares OO scores
against `.punt-labs/oo-ratchet/oo-baseline.json` and fails if any metric regresses on a touched
file. After improving OO quality, run `make update-oo` and stage
`.punt-labs/oo-ratchet/oo-baseline.json` and `.punt-labs/oo-ratchet/oo-audit.jsonl` in the same commit.

Coupling uses Lux's broad stateless-value LCOM exemption, a default fan-out cap,
and higher caps for wiring hubs, configured under `[tool.oo-ratchet.coupling]` in
`pyproject.toml`. Run `make update-coupling` after improvements. For an audited,
bounded bless, pass repository-relative paths:
`make bless-coupling FILES=src/punt_lux/a.py,src/punt_lux/b.py REASON="explanation"`;
this refuses metrics that exceed both their configured cap and baseline.
Stage `.punt-labs/oo-ratchet/coupling-baseline.json` and `.punt-labs/oo-ratchet/coupling-audit.jsonl` together.

`make lint` runs `make check-comments` (rejects commented-out code and tracker
references in Python prose), `make check-docstrings` (public docstrings and
documented argument names), `make check-installer` (ShellCheck), and these:

```bash
uv run --extra display ruff check .
```

```bash
uv run --extra display ruff format --check .
```

```bash
npx markdownlint-cli2 "**/*.md" "#node_modules"
```

```bash
scripts/check-plugin-surface.sh
```

`make check-models` requires the `fuzz` Z typechecker and ProB's `probcli` in
addition to the Python and Node tools; `make check` does not run it. The
[model CI workflow](.github/workflows/models.yml) does not run on pull requests
or pushes. It runs only on request (Actions > Models > Run workflow), so run
`make check-models` locally when you change a `.tex` model or a
`scripts/models/verify_*_model.sh` script. The workflow records the pinned tool
versions and installation recipe. ProB defaults to
`~/Applications/ProB/probcli`; for an installation on `PATH`, set `PROBCLI` to
its path when running `make check-models`.

`make type` runs these over `src`, `packages` and `tests`. pyright runs through `npx` because the display extras
confuse uv's pyright wrapper:

```bash
uv run --extra display mypy src packages tests/
```

```bash
npx pyright src packages tests/
```

### Running Tests

Unit tests (the tier `make check` runs):

```bash
make test
```

Integration tests (no display needed):

```bash
make test-integration
```

End-to-end tests that need no GUI window:

```bash
make test-e2e
```

This target invokes pytest directly; it does not install Lux. The macOS E2E
job runs `make install` separately before calling it.

End-to-end tests that open a real ImGui window (local only):

```bash
make test-e2e-gui
```

New features should have unit tests at minimum.

### Running Your Changes

Reinstall the local build and restart the services so they pick up your code
changes:

```bash
make restart
```

`make restart` restarts a running `luxd-pty` first, preserving its terminal
programs by default, then restarts the Hub, Display, and Files if Files is
running. `make reload` reinstalls the build and restarts the Hub and any
running Files service without restarting the Display or `luxd-pty`. To also
restart the Display without restarting `luxd-pty`, run
`make reload && lux display restart`.

The Claude Code plugin (its `plugin.json`, the `/lux` command, the session
hooks, and the skills) lives in `plugin/`, separate from the Python package in
`src/`. A marketplace install fetches only that directory. Load it for local
testing:

```bash
claude --plugin-dir plugin
```

The wheel bundles OpenCode, Pi and Devin. Claude Code uses the marketplace.
Users install and upgrade through `install.sh`. `make install` and
`make install-opencode` are developer tools for testing a local build.
The default developer install also refreshes an existing managed OpenCode
registration. `make restart` and `make reload` use that same install step.
Use `make install-opencode` for a first registration or to request a refresh
when using a custom `UV_TOOL_DIR` or `UV_TOOL_BIN_DIR`. An isolated build
with either variable set leaves the normal registration alone by default.

### OpenCode Installer Acceptance

Use Linux with Xvfb, xdotool, ImageMagick, tmux and OpenCode on PATH. From
the repository root, build the three wheels for `install.sh` in `dist/`:

```bash
uv sync --locked --extra display
```

```bash
uv run --locked python tools/opencode_release.py
```

```bash
uv build --wheel --all-packages
```

```bash
npm --prefix plugins/opencode run test:installed -- --tui
```

The test uses `UV_CONSTRAINT` to select the local packages for the version
pinned by `install.sh`. Set `LUX_TEST_PREVIOUS_WHEELS` to an absolute directory
with a distinct build of the same version to test a changed discovery target.
CI uses a build with an extra source comment for this check. The test also
reinstalls the candidate with wake enabled. Screenshots go to `.tmp/opencode/`.
Use `--packed` separately for the npm package test.

### Visual Verification

To see a branch's code, run the demo stack from that branch's worktree: a
private Hub and Display on a virtual X screen, separate from your own Lux. It
needs Linux with `Xvfb`, `xdotool` and ImageMagick.

```bash
uv run --extra display python -m tools.demo_stack start
```

Show a scene with `demo_stack show`, capture it with
`demo_stack screenshot <png>`, and read the PNG back. Stop the stack with
`demo_stack stop`. [docs/demo-stack.md](docs/demo-stack.md) lists every
subcommand.

To capture the installed Lux window's next painted frame to a PNG:

```bash
lux display screenshot
```

It prints the path, under `/tmp/lux-$USER/screenshots` (or
`$XDG_RUNTIME_DIR/lux/screenshots`), a directory only your user can read. The
`display_screenshot` MCP tool and `GET /display/screenshot` return the picture
itself. The capture is the framebuffer the display just drew, so it needs no
Screen Recording permission, works with the window occluded or on another
Space, and matches what ImGui painted rather than what the window server
composited.

The display cannot create its window while the screen is locked or asleep;
`caffeinate -d` keeps the screen awake for a long demo.

## Code Standards

- **Full type annotations** on every function signature. Avoid `Any` unless required by third-party APIs (e.g., ImGui bindings).
- **Double quotes.** Line length 88.
- **Immutable data models.** `@dataclass(frozen=True)` or pydantic with immutability.
- **No duplication.** If you see two copies, extract one abstraction.
- **No backwards-compatibility shims.** When code changes, callers change.

## Submitting Changes

1. Push your branch and open a pull request.
2. Ensure CI passes on all commits.
3. Respond to review feedback. Each fix commit must also pass quality gates.
4. Once approved and green, the PR will be merged.

### What Makes a Good PR

- Clear title and description explaining *why*, not just *what*.
- Sized for throughput: batch related small changes, or take one coherent slice of a larger one. A PR must revert cleanly as a unit; it need not be pure, and an adjacent fix or cleanup may ride along. See [`docs/WORKFLOW.md`](docs/WORKFLOW.md).
- Tests included for new behavior.
- README updated if user-facing behavior changed.
- CHANGELOG entry for notable changes.

## Reporting Bugs

Open an issue at [github.com/punt-labs/lux/issues](https://github.com/punt-labs/lux/issues) with:

- What you expected to happen.
- What actually happened.
- Steps to reproduce.
- Your environment (OS, Python version, lux version).

## Suggesting Features

Open an issue describing the problem you want to solve, not just the solution you have in mind. Context about your use case helps us evaluate the right approach.

## License

By contributing, you agree that your contributions will be licensed under the [MIT License](LICENSE).
