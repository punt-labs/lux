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

from collections.abc import Callable, Iterator

import pytest

from tests.pty.restart_rig import (
    DaemonProcess,
    HubProcess,
    HubWindows,
    Sandbox,
    wait_until,
)

pytestmark = pytest.mark.integration

_SHORT_GRACE_S = 3.0
_PRODUCTION_GRACE_S = None  # the Hub's own default, 300 s
_WINDOWS_SHOWN_S = 30.0
# The helper's takedown is bounded by 0.2 s; the rest is the Hub removing the
# frames, the REST polls and scheduling on a loaded runner. The production grace
# is 300 s, so this bound is far below anything the grace sweep could satisfy.
_CLEAN_STOP_CLEARS_S = 15.0
# The 3 s grace, the sweep interval, and slack.
_KILL_SWEPT_S = _SHORT_GRACE_S + 20.0
# Adoption happens when the new helper connects; the grace it beats is 300 s.
_KILL_ADOPTED_S = 25.0

_OLD_HOST = "pty-old"
_NEW_HOST = "pty-new"


@pytest.fixture
def sandbox(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Sandbox]:
    box = Sandbox()
    monkeypatch.setenv("HOME", str(box.home))
    failed_before = request.session.testsfailed
    yield box
    if request.session.testsfailed > failed_before:
        print(f"sandbox kept for inspection: {box.home}")
    else:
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


def _two_terminals(daemon: DaemonProcess, hub: HubWindows) -> frozenset[str]:
    opened = frozenset({daemon.open_terminal(), daemon.open_terminal()})
    assert wait_until(lambda: hub.sessions() == opened, _WINDOWS_SHOWN_S), (
        f"the Hub holds {sorted(hub.sessions())}, expected {sorted(opened)}"
    )
    return opened


def _assert_declared_hosts(
    identity: str, old_hosts: frozenset[str], hub: HubWindows
) -> None:
    """Check the Hub's roster says the two instances really differ, or match.

    The new helper registers a moment after its daemon starts accepting, so the
    roster is polled for the new host rather than read once.
    """
    assert old_hosts, "the Hub lists no luxd-pty session for the old instance"
    if identity == "same":
        assert hub.daemon_hosts() == old_hosts, (
            f"expected one identity, the Hub saw {sorted(old_hosts)} then "
            f"{sorted(hub.daemon_hosts())}"
        )
        return
    assert old_hosts == {_OLD_HOST}, f"old declared {sorted(old_hosts)}"
    assert wait_until(lambda: _NEW_HOST in hub.daemon_hosts(), _WINDOWS_SHOWN_S), (
        f"the Hub never listed a luxd-pty on {_NEW_HOST}: {sorted(hub.daemon_hosts())}"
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
    old: DaemonProcess | None = None
    new: DaemonProcess | None = None
    survivors: list[int] = []
    try:
        old = DaemonProcess(sandbox, hostname=old_host, label="old")
        before = _two_terminals(old, hub)
        old_hosts = hub.daemon_hosts()
        end_old(old)

        new = DaemonProcess(sandbox, hostname=new_host, label="new")
        fresh = new.open_terminal()
        _assert_declared_hosts(identity, old_hosts, hub)
        assert wait_until(lambda: hub.sessions() == {fresh}, clears_within_s), (
            f"after {clears_within_s:.0f} s the Hub holds {sorted(hub.sessions())}, "
            f"expected only {fresh}; the old instance had {sorted(before)}"
        )
        assert fresh not in before
    finally:
        for daemon in (old, new):
            if daemon is not None:
                survivors.extend(daemon.reap())
    assert not survivors, f"processes of the test's daemons outlived it: {survivors}"


@pytest.mark.parametrize("identity", ["same", "different"])
def test_clean_stop_and_restart_leaves_only_the_new_instances_windows(
    sandbox: Sandbox,
    start_hub: Callable[[float | None], HubWindows],
    identity: str,
) -> None:
    hub = start_hub(_PRODUCTION_GRACE_S)

    def _stop_and_expect_windows_gone(old: DaemonProcess) -> None:
        old.stop()
        assert wait_until(lambda: not hub.sessions(), _CLEAN_STOP_CLEARS_S), (
            f"windows left after a clean stop: {sorted(hub.sessions())}"
        )

    _stopped_and_restarted(
        sandbox, hub, identity, _stop_and_expect_windows_gone, _WINDOWS_SHOWN_S
    )


@pytest.mark.parametrize("identity", ["same", "different"])
def test_killed_daemon_and_helper_leave_only_the_new_instances_windows(
    sandbox: Sandbox,
    start_hub: Callable[[float | None], HubWindows],
    identity: str,
) -> None:
    hub = start_hub(_SHORT_GRACE_S)

    _stopped_and_restarted(
        sandbox, hub, identity, DaemonProcess.kill_with_helper, _KILL_SWEPT_S
    )


def test_a_new_helper_with_the_same_identity_adopts_and_removes_the_dead_windows(
    sandbox: Sandbox, start_hub: Callable[[float | None], HubWindows]
) -> None:
    hub = start_hub(_PRODUCTION_GRACE_S)

    _stopped_and_restarted(
        sandbox, hub, "same", DaemonProcess.kill_with_helper, _KILL_ADOPTED_S
    )
