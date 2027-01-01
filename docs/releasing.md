# Releasing Lux

Use `/punt:auto release [version=X.Y.Z]`. Lux is a CLI + Plugin Hybrid — releases publish to both PyPI (`punt-lux`) and the marketplace. Dev plugin testing: `claude --plugin-dir plugin` loads `lux-dev` alongside prod — the argument is the plugin root, which is `plugin/`, not the repo root.

**Workspace version step:** in release Phase 2, immediately after the root version bump and before the lock refresh, run `make sync-workspace-version`. It mirrors the root version into `punt-lux-client`, `punt-service`, `punt-lux-files` and the exact dependency pins; include all four manifests and `uv.lock` in the release commit. Build with `uv build --all-packages`. `tests/test_workspace.py` rejects drift. See `docs/workspace.md`.

**Trusted Publishers:** all workspace packages use `testpypi` on TestPyPI and
`release` on PyPI. See [workspace releases](./workspace.md#release-versions)
for publish order and partial-release recovery.

## Standalone `lux-trust` binaries

`make go-lint go-test` checks the standalone Go module. `make go-lint` installs
the pinned, checksum-verified linter if needed. `make go-test` writes
`packages/lux-trust/coverage.out` and prints statement coverage locally and in CI.
`make go-build` builds a local executable. The Go module uses its own output
directory and does not change the wheel, sdist, or PyPI publish jobs.

`make go-release-binaries GO_VERSION=X.Y.Z` builds the four raw executables in
`packages/lux-trust/dist/release/`: `lux-trust-darwin-arm64`,
`lux-trust-darwin-amd64`, `lux-trust-linux-arm64` and `lux-trust-linux-amd64`, plus
`checksums.txt`. The
separate **Lux Trust Release Candidate** workflow builds them once for the Lux
`vX.Y.Z` tag and verifies the version and checksums on native runners. Manual
dispatch of that workflow can test a candidate without running the PyPI release
workflow. Neither the candidate workflow nor the Make target publishes anything.

For an authorized release, wait for all four native checks, then attach the
exact five files from that tagged workflow run to the GitHub Release for the
same `vX.Y.Z` tag, after the release exists and before announcing the installer
for that version. Do not rebuild for upload. The installer fetches the
platform executable and checksum manifest from that tag, checks the digest
and embedded version, and installs the executable next to `lux`.
Lux v0.41.0 did not ship these assets, so its installer leaves `lux-trust`
unchanged.

## Plugin packaging

**The shippable plugin lives in `plugin/`.** `plugin/.claude-plugin/`, `plugin/commands/`, `plugin/hooks/`, and `plugin/skills/` are the only directories a marketplace install fetches: the catalog entry uses Claude Code's `git-subdir` source (`"path": "plugin"`), which is a blobless partial clone plus a cone sparse-checkout. Nothing outside `plugin/` may be referenced from inside it, and `${CLAUDE_PLUGIN_ROOT}` resolves to `plugin/`. The wheel ships `src/punt_lux` only (`uv_build`), so no plugin file is packaged.

Release scripts: `scripts/release-plugin.sh` (swap `lux-dev` → `lux`), `scripts/restore-dev-plugin.sh` (restore dev state after tag).

**Clean tree:** `.gitignore` must cover all transient files (`.coverage`, `*.ini`, `demos/`, `__pycache__/`, LaTeX artifacts) — `punt release run` checks for a clean working tree.
