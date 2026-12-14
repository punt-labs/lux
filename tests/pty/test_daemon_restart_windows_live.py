"""Restarting ``luxd-pty`` leaves the Hub no terminal window of the old instance.

A real ``luxd-hub`` and real ``luxd-pty`` processes, with real login shells. The
daemon stops cleanly (SIGTERM) or dies hard (SIGKILL of the daemon and its menu
helper); a new instance starts; the Hub's own scene list is the evidence.

Each case runs twice: the new instance declares the same Hub identity as the old
one, and a different identity. The second is the contract that survives an
instance id in the identity: removal must not rely on the new helper adopting the
old helper's windows.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from tests.pty.restart_rig import (
    DaemonProcess,
    HubProcess,
    HubWindows,
    Sandbox,
    wait_until,
)

pytestmark = pytest.mark.integration

_GRACE_S = 3.0  # the Hub's owned-frame grace for these cases (production: 300 s)
_WINDOWS_SHOWN_S = 30.0
_CLEAN_STOP_CLEARS_S = 2.0  # the helper's shutdown takedown is bounded by 0.2 s
_KILL_CLEARS_S = _GRACE_S + 20.0  # grace, the sweep interval, and slack


@pytest.fixture
def sandbox(monkeypatch: pytest.MonkeyPatch) -> Iterator[Sandbox]:
    box = Sandbox()
    monkeypatch.setenv("HOME", str(box.home))
    yield box
    box.remove()


@pytest.fixture
def hub(sandbox: Sandbox) -> Iterator[HubWindows]:
    process = HubProcess(sandbox, grace_seconds=_GRACE_S)
    try:
        process.wait_listening()
        yield HubWindows()
    finally:
        process.stop()


def _hostnames(identity: str) -> tuple[str | None, str | None]:
    """Return the old and new instance's declared host for ``identity``."""
    return (None, None) if identity == "same" else ("pty-old", "pty-new")


def _two_terminals(daemon: DaemonProcess, hub: HubWindows) -> frozenset[str]:
    opened = frozenset({daemon.open_terminal(), daemon.open_terminal()})
    assert wait_until(lambda: hub.sessions() == opened, _WINDOWS_SHOWN_S), (
        f"the Hub holds {sorted(hub.sessions())}, expected {sorted(opened)}"
    )
    return opened


@pytest.mark.parametrize("identity", ["same", "different"])
def test_clean_stop_and_restart_leaves_only_the_new_instances_windows(
    sandbox: Sandbox, hub: HubWindows, identity: str
) -> None:
    old_host, new_host = _hostnames(identity)
    old = DaemonProcess(sandbox, hostname=old_host)
    new: DaemonProcess | None = None
    try:
        before = _two_terminals(old, hub)
        old.stop()
        assert wait_until(lambda: not hub.sessions(), _CLEAN_STOP_CLEARS_S), (
            f"windows left after a clean stop: {sorted(hub.sessions())}"
        )

        new = DaemonProcess(sandbox, hostname=new_host)
        fresh = new.open_terminal()
        assert wait_until(lambda: hub.sessions() == {fresh}, _WINDOWS_SHOWN_S), (
            f"the Hub holds {sorted(hub.sessions())}, expected only {fresh}"
        )
        assert fresh not in before
    finally:
        old.reap()
        if new is not None:
            new.reap()


@pytest.mark.parametrize("identity", ["same", "different"])
def test_killed_daemon_and_helper_leave_only_the_new_instances_windows(
    sandbox: Sandbox, hub: HubWindows, identity: str
) -> None:
    old_host, new_host = _hostnames(identity)
    old = DaemonProcess(sandbox, hostname=old_host)
    new: DaemonProcess | None = None
    try:
        before = _two_terminals(old, hub)
        old.kill_with_helper()

        new = DaemonProcess(sandbox, hostname=new_host)
        fresh = new.open_terminal()
        assert wait_until(lambda: hub.sessions() == {fresh}, _KILL_CLEARS_S), (
            f"after {_KILL_CLEARS_S:.0f} s the Hub holds {sorted(hub.sessions())}, "
            f"expected only {fresh}; the killed instance had {sorted(before)}"
        )
    finally:
        old.reap()
        if new is not None:
            new.reap()
