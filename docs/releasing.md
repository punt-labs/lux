# Releasing Lux

Use `/punt:auto release [version=X.Y.Z]`. Lux is a CLI + Plugin Hybrid — releases publish to both PyPI (`punt-lux`) and the marketplace. Dev plugin testing: `claude --plugin-dir plugin` loads `lux-dev` alongside prod — the argument is the plugin root, which is `plugin/`, not the repo root.

**Workspace version step:** in release Phase 2, immediately after the root version bump and before the lock refresh, run `make sync-workspace-version`. It mirrors the root version into `punt-lux-client`, `punt-service`, `punt-lux-files`, `punt-lux-test` and the exact dependency pins; include all five manifests and `uv.lock` in the release commit. Use `make build` for the complete local build. `tests/test_workspace.py` rejects drift. See [workspace releases](./workspace.md#release-versions).

**Trusted Publishers:** `punt-service`, `punt-lux-client`, `punt-lux-files` and
`punt-lux` use `testpypi` on TestPyPI and `release` on PyPI. The
`punt-lux-test` applet is built but not published. See
[workspace releases](./workspace.md#release-versions) for publish order and
partial-release recovery.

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

**The Claude Code marketplace plugin lives in `plugin/`.** The catalog
entry uses Claude Code's `git-subdir` source (`"path": "plugin"`). Nothing
outside `plugin/` may be referenced from inside it, and
`${CLAUDE_PLUGIN_ROOT}` resolves to `plugin/`. This plugin is not in the wheel.

The Lux wheel bundles [OpenCode, Pi, and Devin](../plugins/README.md) as
`opencode.zip`, `pi.zip`, and `devin.zip`. Both `make build` and release
CI run `tools/opencode_release.py` to generate these archives before
`uv build --all-packages`.

Release scripts: `scripts/release-plugin.sh` (swap `lux-dev` → `lux`), `scripts/restore-dev-plugin.sh` (restore dev state after tag).

**Clean tree:** `.gitignore` must cover all transient files (`.coverage`, `*.ini`, `demos/`, `__pycache__/`, LaTeX artifacts) — `punt release run` checks for a clean working tree.
