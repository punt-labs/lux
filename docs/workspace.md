# Python workspace

The workspace contains five Python distributions, all built with `uv_build`.
The four release targets are the root project `punt-lux`,
`packages/punt-lux-client`, `packages/punt-service` and
`packages/punt-lux-files` (the file browser).
`packages/punt-lux-test` is the optional workspace-only `lux-test` applet.
It has a separate wheel and is not installed by the normal Lux tool install.
`uv sync --locked --extra display` installs all five editable distributions.
`make build` builds all five wheels and source distributions
(`uv build --all-packages`) and runs `twine check` on them. `punt_lux` is a
namespace package split across `punt-lux` and `punt-lux-client`, so no
`punt_lux/__init__.py` belongs in any wheel.

## Release versions

All five project versions and the exact internal dependency pins must agree.
`tests/test_workspace.py` enforces this. Do not bump them for ordinary changes.

The shared `punt release run` implementation bumps only the root
`pyproject.toml` in Phase 2, before its lock refresh and build. It does not
discover workspace members. The Lux companion operation is:

```bash
make sync-workspace-version
```

Run it on the release branch after the root release bump and before the build
gate; it synchronizes the members and exact pins, then refreshes `uv.lock`.
Include all five manifests and the lock in the release commit. If the shared
release driver has already reached the build, its version assertion fails
closed: synchronize, commit the mirrors, then resume `punt release run` with
`--resume-from build`. `make sync-workspace-version VERSION=X.Y.Z` can also
perform the five-manifest version change as one operation. Plugin, installer
and changelog mirrors remain the shared Phase 2's responsibility.

Release CI uploads artifacts for the four release targets. It does not
publish `punt-lux-test`.
The workflow targets `punt-service`, `punt-lux-client`,
`punt-lux-files` and `punt-lux` in that order, using `testpypi` on TestPyPI and
`release` on PyPI. Each package needs its own Trusted Publisher on both indexes
before its first release; without one its publish job fails.

The PyPI service job waits for a TestPyPI install and import of `punt-service`.
The client and Lux PyPI jobs wait for the full Lux TestPyPI smoke test.
The Files PyPI job waits for the TestPyPI Files install smoke test and the
client PyPI publish.
To recover a partial release, fix the failure and select **Re-run failed jobs**
on the original Actions run while its build artifacts are still available.
Successful publish jobs are not rerun.

`punt-lux-files` declares the `lux-files` command, which installs into the
same tool environment as `lux`. Neither `punt-lux-client` nor `punt-service`
declares a CLI entry point. Lux's other scripts and its extras live in the root
`punt-lux` project. No publishing action is
required to test the workspace locally.

## Ratchets

The OO, coupling, and suppression checks each scan four source sets:

- `punt_lux`: `src/punt_lux` and `packages/punt-lux-client/src/punt_lux`
  share one namespace and are scanned together.
- `punt_service`: `packages/punt-service/src/punt_service`.
- `punt_lux_files`: `packages/punt-lux-files/src/punt_lux_files`.
- `punt_lux_test`: `packages/punt-lux-test/src/punt_lux_test`.

Baseline and waiver keys are repository-relative paths.

`make check-oo` requires an improvement on the Lux scan, unless every touched
file already meets every target. The other three
scans run with `--allow-no-improvement`: they reject regressions but do not
demand an improvement.

The suppression tool keeps one snapshot for the repository, not one per
namespace. `make update-suppressions` writes the Lux snapshot and checks the
other three source sets without overwriting that snapshot. The suppression
checks compare live source at the Git base, not snapshot totals.

The development ratchet is pinned to the published `punt-oo-ratchet==0.19.0`
release from PyPI.
