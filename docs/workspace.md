# Published workspace

The root project is `punt-lux`; the other published members are
`packages/punt-lux-client` and `packages/punt-service`. All use `uv_build`.
`uv sync --locked --extra display` installs all three editable distributions.
`make build` builds all three wheels and source distributions
(`uv build --all-packages`) and runs `twine check` on them. `punt_lux` is a
namespace package split across `punt-lux` and `punt-lux-client`, so no
`punt_lux/__init__.py` belongs in any wheel.

## Release versions

All three project versions and both exact internal dependency pins must agree.
`tests/test_workspace.py` enforces this. Do not bump them for ordinary changes.

The shared `punt release run` implementation bumps only the root
`pyproject.toml` in Phase 2, before its lock refresh and build. It does not
discover workspace members. The Lux companion operation is:

```bash
make sync-workspace-version
```

Run it on the release branch after the root release bump and before the build
gate; it synchronizes both members and exact root pins, then refreshes `uv.lock`.
Include all three manifests and the lock in the release commit. If the shared
release driver has already reached the build, its version assertion fails
closed: synchronize, commit the mirrors, then resume `punt release run` with
`--resume-from build`. `make sync-workspace-version VERSION=X.Y.Z` can also
perform the three-manifest version change as one operation. Plugin, installer
and changelog mirrors remain the shared Phase 2's responsibility.

Release CI builds all three distributions once and uploads one artifact per
package. Each index publishes `punt-service`, `punt-lux-client`, and `punt-lux`
in that order, using `testpypi` on TestPyPI and `release` on PyPI.

The PyPI service job waits for a TestPyPI install and import of `punt-service`.
The client and Lux PyPI jobs wait for the full Lux TestPyPI smoke test.
To recover a partial release, fix the failure and select **Re-run failed jobs**
on the original Actions run while its build artifacts are still available.
Successful publish jobs are not rerun.

Neither `punt-lux-client` nor `punt-service` declares a CLI entry point.
Lux's scripts and extras live in the root `punt-lux` project. No publishing action is
required to test the workspace locally.

## Ratchets

Every ratchet target runs twice. The Lux scan joins `src/punt_lux` and
`packages/punt-lux-client/src/punt_lux` with `--namespace punt_lux`. The
`punt-service` distribution, which holds no Lux-specific code, is scanned
separately with `--namespace punt_service`. Baseline and waiver keys are
repository-relative paths, and the shared baseline files hold rows for both
scans.

`make check-oo` requires an improvement on the Lux scan, unless every touched
file already meets every target. The `punt_service`
scan runs with `--allow-no-improvement`: it rejects regressions but does not
demand an improvement.

The suppression tool keeps one snapshot for the repository, not one per
namespace. `make update-suppressions` writes the Lux snapshot and only checks
`punt_service`, so it never overwrites that snapshot. Both checks compare live
source at the Git base, not snapshot totals.

The development ratchet is pinned to the published `punt-oo-ratchet==0.15.0`
release from PyPI.
