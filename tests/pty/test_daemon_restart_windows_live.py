"""Restarting ``luxd-pty`` leaves the Hub no terminal window of the old instance.

A real ``luxd-hub`` and real ``luxd-pty`` processes, with real login shells. The
daemon stops cleanly (SIGTERM) or dies hard (SIGKILL of the daemon and its menu
helper); a new instance starts; the Hub's own scene list is the evidence.

Each case runs twice: the new instance declares the same Hub identity as the old
one, and a different identity. The second is the contract that survives an
instance id in the identity: removal must not rely on the new helper adopting the
old helper's windows. Every run first reads the declared hosts back from the Hub,
so an identity shim that stopped loading fails the test instead of turning the
"different" case into a second "same" case.

The Hub's grace period decides which mechanism a case proves:

* a clean stop runs against the production 300 s grace, so a window gone within
  seconds was removed by the helper's takedown, never by the grace sweep;
* a kill runs against a 3 s grace, so the sweep is what removes the old windows
  of a different identity;
* a kill with the same identity runs against the 300 s grace, so only the new
  helper adopting its predecessor's windows can clear them in time.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator

import pytest

from tests.pty.restart_rig import (
    DaemonProcess,
    HubProcess,
    HubWindows,
    Sandbox,
    reap_all,
    wait_until,
)

pytestmark = pytest.mark.integration

_SHORT_GRACE_S = 3.0
# PY-TS-14: None is a real state, "leave the variable unset", so the Hub runs its
# own production default (300 s) instead of this file restating the number.
_PRODUCTION_GRACE_S = None
_PRODUCTION_GRACE_NOMINAL_S = 300.0
_WINDOWS_SHOWN_S = 30.0
# Every bound counts from the moment the old daemon was signalled, so it includes
# starting the new daemon and opening a terminal on it.
#
# The helper's takedown is bounded by 0.2 s; the rest is the Hub removing the
# frames, the REST polls and scheduling on a loaded runner. The production grace
# is 300 s, so this bound is far below anything the grace sweep could satisfy.
_CLEAN_STOP_CLEARS_S = 15.0
_CLEAN_RESTART_CLEARS_S = 45.0
# The 3 s grace, the sweep interval, a daemon start, and slack.
_KILL_SWEPT_S = _SHORT_GRACE_S + 40.0
# Adoption happens when the new helper connects; the grace it beats is 300 s.
_KILL_ADOPTED_S = 40.0

_OLD_HOST = "pty-old"
_NEW_HOST = "pty-new"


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
def start_hub(sandbox: Sandbox) -> Iterator[Callable[[float | None], HubWindows]]:
    """Start the sandbox's Hub with the given grace (None: the production one)."""
    started: list[HubProcess] = []

    def _start(grace_seconds: float | None) -> HubWindows:
        process = HubProcess(sandbox, grace_seconds=grace_seconds)
        started.append(process)
        process.wait_listening()
        return HubWindows()

    yield _start
    for process in started:
        process.stop()


def _hostnames(identity: str) -> tuple[str | None, str | None]:
    """Return the old and new instance's declared host for ``identity``."""
    return (None, None) if identity == "same" else (_OLD_HOST, _NEW_HOST)


def _holds_within(check: Callable[[], bool], started_at: float, bound_s: float) -> bool:
    """Say whether ``check`` held no later than ``bound_s`` after ``started_at``.

    ``wait_until`` evaluates its predicate once more after its deadline, so a
    success is only inside the bound if the clock says so too.
    """
    remaining = max(0.0, bound_s - (time.monotonic() - started_at))
    return wait_until(check, remaining) and time.monotonic() - started_at <= bound_s


def _kill_and_expect_windows_to_outlive_it(
    hub: HubWindows, grace_s: float
) -> Callable[[DaemonProcess], None]:
    """Return an end-of-life step: kill the daemon, check its windows still stand.

    Right after the kill the Hub must still hold every window, well inside the
    grace: a window already gone would have been taken down by the dying helper,
    not removed by the sweep or adopted by the next instance.
    """

    def _end(old: DaemonProcess) -> None:
        held = hub.sessions()
        killed_at = time.monotonic()
        old.kill_with_helper()
        now_held = hub.sessions()
        elapsed = time.monotonic() - killed_at
        assert elapsed < grace_s, (
            f"{elapsed:.1f} s passed after the kill, not inside the {grace_s:.0f} s "
            "grace, so a window still standing would prove nothing"
        )
        assert now_held == held, (
            f"{elapsed:.1f} s after SIGKILL the Hub holds {sorted(now_held)}, "
            f"expected the old windows {sorted(held)} to outlive the daemon"
        )

    return _end


def _two_terminals(daemon: DaemonProcess, hub: HubWindows) -> frozenset[str]:
    first, second = daemon.open_terminal(), daemon.open_terminal()
    assert first != second, f"two terminals share the session id {first}"
    opened = frozenset({first, second})
    assert wait_until(lambda: hub.sessions() == opened, _WINDOWS_SHOWN_S), (
        f"the Hub holds {sorted(hub.sessions())}, expected {sorted(opened)}"
    )
    return opened


def _assert_new_helper_declared(
    identity: str, old_hosts: frozenset[str], fresh: str, hub: HubWindows
) -> None:
    """Check the helper that opened the new window declared the expected host.

    The owner of a window is the helper session that wrote it, so reading it back
    names the new helper's own identity. The old helper's leased session cannot
    satisfy this: it wrote none of the new window's content. With the same
    identity the host is the old one; with a different identity it is the shim's
    new host, which an identity shim that stopped loading would not produce.
    """
    expected = old_hosts if identity == "same" else frozenset({_NEW_HOST})
    assert wait_until(lambda: hub.window_hosts(fresh) == expected, _WINDOWS_SHOWN_S), (
        f"the window {fresh} is owned by hosts {sorted(hub.window_hosts(fresh))}, "
        f"expected {sorted(expected)} (the old helper declared {sorted(old_hosts)})"
    )


def _stopped_and_restarted(
    sandbox: Sandbox,
    hub: HubWindows,
    identity: str,
    end_old: Callable[[DaemonProcess], None],
    clears_within_s: float,
) -> None:
    """Open two windows, end the old daemon, start a new one, check the Hub."""
    old_host, new_host = _hostnames(identity)
    daemons: list[DaemonProcess] = []
    try:
        old = DaemonProcess(sandbox, hostname=old_host, label="old")
        daemons.append(old)
        before = _two_terminals(old, hub)
        old_hosts = hub.window_hosts(next(iter(before)))
        assert len(old_hosts) == 1, f"the old windows are owned by {sorted(old_hosts)}"
        if identity == "different":
            assert old_hosts == {_OLD_HOST}, f"old helper declared {sorted(old_hosts)}"
        ended_at = time.monotonic()
        end_old(old)

        new = DaemonProcess(sandbox, hostname=new_host, label="new")
        daemons.append(new)
        fresh = new.open_terminal()
        _assert_new_helper_declared(identity, old_hosts, fresh, hub)
        assert _holds_within(
            lambda: hub.sessions() == {fresh}, ended_at, clears_within_s
        ), (
            f"{clears_within_s:.0f} s after the old daemon was signalled the Hub "
            f"holds {sorted(hub.sessions())}, expected only {fresh}; "
            f"the old instance had {sorted(before)}"
        )
        assert fresh not in before
    except BaseException as failure:
        report = reap_all(daemons)
        if report.survivors:
            failure.add_note(
                f"processes of the test's daemons outlived it: {report.survivors}"
            )
        for error in report.errors:
            failure.add_note(f"reaping a daemon failed: {error!r}")
        raise
    report = reap_all(daemons)
    if report.errors:
        first, *rest = report.errors
        for error in rest:
            first.add_note(f"reaping a daemon failed: {error!r}")
        if report.survivors:
            first.add_note(
                f"processes of the test's daemons outlived it: {report.survivors}"
            )
        raise first
    assert not report.survivors, (
        f"processes of the test's daemons outlived it: {report.survivors}"
    )


@pytest.mark.parametrize("identity", ["same", "different"])
def test_clean_stop_and_restart_leaves_only_the_new_instances_windows(
    sandbox: Sandbox,
    start_hub: Callable[[float | None], HubWindows],
    identity: str,
) -> None:
    hub = start_hub(_PRODUCTION_GRACE_S)

    def _stop_and_expect_windows_gone(old: DaemonProcess) -> None:
        signalled_at = time.monotonic()
        old.stop()
        assert _holds_within(
            lambda: not hub.sessions(), signalled_at, _CLEAN_STOP_CLEARS_S
        ), (
            f"windows left {_CLEAN_STOP_CLEARS_S:.0f} s after SIGTERM: "
            f"{sorted(hub.sessions())}"
        )

    _stopped_and_restarted(
        sandbox, hub, identity, _stop_and_expect_windows_gone, _CLEAN_RESTART_CLEARS_S
    )


@pytest.mark.parametrize("identity", ["same", "different"])
def test_killed_daemon_and_helper_leave_only_the_new_instances_windows(
    sandbox: Sandbox,
    start_hub: Callable[[float | None], HubWindows],
    identity: str,
) -> None:
    hub = start_hub(_SHORT_GRACE_S)

    _stopped_and_restarted(
        sandbox,
        hub,
        identity,
        _kill_and_expect_windows_to_outlive_it(hub, _SHORT_GRACE_S),
        _KILL_SWEPT_S,
    )


def test_a_new_helper_with_the_same_identity_adopts_and_removes_the_dead_windows(
    sandbox: Sandbox, start_hub: Callable[[float | None], HubWindows]
) -> None:
    hub = start_hub(_PRODUCTION_GRACE_S)

    _stopped_and_restarted(
        sandbox,
        hub,
        "same",
        _kill_and_expect_windows_to_outlive_it(hub, _PRODUCTION_GRACE_NOMINAL_S),
        _KILL_ADOPTED_S,
    )
