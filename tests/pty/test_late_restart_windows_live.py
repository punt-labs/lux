"""A terminal daemon restarted after its lease lapsed leaves no old window behind.

A real ``luxd-hub`` on the production 300 s grace period and real ``luxd-pty``
processes. The daemon and its menu helper are killed, and the Hub is observed
until it has reaped the helper's 30 s lease and dropped the owner of each window.
A replacement then starts under the same Hub identity, well inside the grace
period, and the Hub's scene list must hold only the replacement's window.
"""

from __future__ import annotations

import time
from collections.abc import Iterator

import pytest

from tests.pty.restart_rig import (
    DaemonProcess,
    HubProcess,
    HubWindows,
    Sandbox,
    reap_all,
    wait_until,
)

# Integration for the CI job that gates; slow because every bound here is a
# wall-clock one that tracks machine load (``make test-slow`` runs it too).
pytestmark = [pytest.mark.integration, pytest.mark.slow]

_WINDOWS_SHOWN_S = 30.0
# The helper's 30 s lease, the Hub's 15 s sweep interval, and slack.
_LEASE_REAPED_S = 120.0
# Starting a daemon, opening a terminal, and the helper reconciling. Far below the
# 300 s grace period, so only the new helper or the Hub's lease handling can
# account for the old windows in time.
_REPLACEMENT_CLEARS_S = 40.0
_GRACE_NOMINAL_S = 300.0


@pytest.fixture
def sandbox(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Sandbox]:
    box = Sandbox()
    monkeypatch.setenv("HOME", str(box.home))
    request.node.add_report_section(
        "setup", "sandbox", f"{box.home} (kept when the test fails)"
    )
    failed_before = request.session.testsfailed
    yield box
    if request.session.testsfailed == failed_before:
        box.remove()


@pytest.fixture
def hub(sandbox: Sandbox) -> Iterator[HubWindows]:
    process = HubProcess.with_production_grace(sandbox)
    try:
        process.wait_listening()
        yield HubWindows(sandbox.daemon_socket)
    finally:
        process.stop()


def test_a_replacement_after_the_lease_lapsed_leaves_only_its_own_window(
    sandbox: Sandbox, hub: HubWindows
) -> None:
    daemons: list[DaemonProcess] = []
    try:
        old = DaemonProcess(sandbox, hostname=None, label="old")
        daemons.append(old)
        first, second = old.open_terminal(), old.open_terminal()
        before = frozenset({first, second})
        assert wait_until(lambda: hub.sessions() == before, _WINDOWS_SHOWN_S), (
            f"the Hub holds {sorted(hub.sessions())}, expected {sorted(before)}"
        )

        killed_at = time.monotonic()
        old.kill_with_helper()

        assert wait_until(
            lambda: all(not hub.window_hosts(session) for session in before),
            _LEASE_REAPED_S,
        ), "the Hub never dropped the owner of the old windows"
        assert hub.sessions() == before, "the lapse removed the windows"
        lapsed_after = time.monotonic() - killed_at
        assert lapsed_after < _GRACE_NOMINAL_S, (
            f"the lease lapsed {lapsed_after:.0f} s after the kill, not inside the "
            f"{_GRACE_NOMINAL_S:.0f} s grace period"
        )

        replaced_at = time.monotonic()
        new = DaemonProcess(sandbox, hostname=None, label="new")
        daemons.append(new)
        fresh = new.open_terminal()
        assert fresh not in before

        remaining = max(0.0, _REPLACEMENT_CLEARS_S - (time.monotonic() - replaced_at))
        only_fresh = frozenset({fresh})
        cleared = wait_until(lambda: hub.sessions() == only_fresh, remaining)
        assert cleared, (
            f"{time.monotonic() - replaced_at:.0f} s after the replacement started, "
            f"{lapsed_after:.0f} s after the kill, the Hub holds "
            f"{sorted(hub.sessions())}, expected only {fresh}; the old instance had "
            f"{sorted(before)}, now owned by "
            f"{ {s: sorted(map(str, hub.window_hosts(s))) for s in before} }"
        )
    except BaseException as failure:
        report = reap_all(daemons)
        if report.survivors:
            failure.add_note(f"processes outlived the test: {report.survivors}")
        for error in report.errors:
            failure.add_note(f"reaping a daemon failed: {error!r}")
        raise
    report = reap_all(daemons)
    if report.errors:
        raise report.errors[0]
    assert not report.survivors, f"processes outlived the test: {report.survivors}"
