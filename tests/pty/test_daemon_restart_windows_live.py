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

import threading
import time
from collections.abc import Callable, Iterator
from typing import NamedTuple, Self, final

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
# Starting the replacement daemon is bounded by its own startup timeout and is not
# part of any bound below. A watcher polls the Hub from a thread of its own and
# records when the old windows were first all gone, so a bound measures the Hub,
# not how long the replacement took to start.
#
# The helper's takedown is bounded by 0.2 s; the rest is the Hub removing the
# frames, the REST polls and scheduling on a loaded runner. The production grace
# is 300 s, so this bound is far below anything the grace sweep could satisfy.
_CLEAN_STOP_CLEARS_S = 15.0
# The 3 s grace, then the sweep running (it sleeps until the next expiry), the
# REST polls and scheduling on a loaded runner.
_SWEEP_MARGIN_S = 7.0
_KILL_SWEPT_S = _SHORT_GRACE_S + _SWEEP_MARGIN_S
# Adoption happens when the new helper connects, before the replacement has
# opened its first terminal; the grace it beats is 300 s.
_ADOPTED_AFTER_READY_S = 10.0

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


class Clearing(NamedTuple):
    """When the old windows must be gone: ``within_s`` after the kill or the restart.

    ``since_ready`` measures from the moment the replacement daemon has opened its
    first terminal; otherwise from the moment the old daemon was ended.
    """

    within_s: float
    since_ready: bool


@final
class _GoneWatch:
    """Records when none of the given windows was held by the Hub any more."""

    _old: frozenset[str]
    _stopped: threading.Event
    _gone_at: float | None
    _thread: threading.Thread
    __slots__ = ("_gone_at", "_old", "_stopped", "_thread")

    def __new__(cls, old: frozenset[str]) -> Self:
        self = super().__new__(cls)
        self._old = old
        self._stopped = threading.Event()
        self._gone_at = None
        self._thread = threading.Thread(target=self._poll, daemon=True)
        self._thread.start()
        return self

    # PY-TS-14: None is "the windows were not yet seen gone"; a time would claim it.
    @property
    def gone_at(self) -> float | None:
        """The ``time.monotonic`` instant the old windows were first all gone."""
        return self._gone_at

    def stop(self) -> None:
        """Stop polling."""
        self._stopped.set()
        self._thread.join(timeout=30)

    def _poll(self) -> None:
        hub = HubWindows()  # its own client: one is not shared across threads
        while not self._stopped.is_set():
            if self._old.isdisjoint(hub.sessions()):
                self._gone_at = time.monotonic()
                return
            self._stopped.wait(0.1)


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
    clearing: Clearing,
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
        watch = _GoneWatch(before)
        try:
            new = DaemonProcess(sandbox, hostname=new_host, label="new")
            daemons.append(new)
            fresh = new.open_terminal()
            ready_at = time.monotonic()
            _assert_new_helper_declared(identity, old_hosts, fresh, hub)
            assert wait_until(lambda: watch.gone_at is not None, _WINDOWS_SHOWN_S), (
                f"the old windows {sorted(before)} were still held "
                f"{time.monotonic() - ended_at:.0f} s after the old daemon ended"
            )
        finally:
            watch.stop()
        gone_at = watch.gone_at
        assert gone_at is not None
        origin = ready_at if clearing.since_ready else ended_at
        assert gone_at - origin <= clearing.within_s, (
            f"the old windows were gone {gone_at - origin:.1f} s after "
            f"{'the replacement was ready' if clearing.since_ready else 'the kill'}, "
            f"later than the allowed {clearing.within_s:.0f} s"
        )
        assert wait_until(lambda: hub.sessions() == {fresh}, _WINDOWS_SHOWN_S), (
            f"the Hub holds {sorted(hub.sessions())}, expected only {fresh}"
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
        sandbox,
        hub,
        identity,
        _stop_and_expect_windows_gone,
        Clearing(_CLEAN_STOP_CLEARS_S, False),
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
        Clearing(_KILL_SWEPT_S, since_ready=False),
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
        Clearing(_ADOPTED_AFTER_READY_S, since_ready=True),
    )
