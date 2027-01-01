"""A second terminal service or Hub under one account leaves the first one alone.

Real ``luxd-hub`` and ``luxd-pty`` processes with real login shells, all under a
private ``HOME``. The first terminal service listens where an installed one does;
the second is given a socket of its own.
"""

from __future__ import annotations

import os
import socket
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

pytestmark = pytest.mark.integration

_WINDOWS_SHOWN_S = 30.0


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
def hub(sandbox: Sandbox) -> Iterator[HubProcess]:
    process = HubProcess.with_production_grace(sandbox)
    try:
        process.wait_listening()
        yield process
    finally:
        process.stop()


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def test_a_second_terminal_service_leaves_the_live_windows_open(
    sandbox: Sandbox, hub: HubProcess
) -> None:
    windows = HubWindows(sandbox.default_socket, sandbox.daemon_socket)
    daemons: list[DaemonProcess] = []
    try:
        live = DaemonProcess(sandbox, hostname=None, label="live", default_socket=True)
        daemons.append(live)
        held = frozenset({live.open_terminal(), live.open_terminal()})
        assert wait_until(lambda: windows.sessions() == held, _WINDOWS_SHOWN_S)

        second = DaemonProcess(sandbox, hostname=None, label="second")
        daemons.append(second)
        fresh = second.open_terminal()
        # Its window shows once its helper has reconciled, which is when it
        # would have closed any window it took for its own.
        assert wait_until(lambda: fresh in windows.sessions(), _WINDOWS_SHOWN_S)
        assert windows.sessions() == held | {fresh}, "the second start closed windows"
        assert HubWindows(sandbox.default_socket).sessions() == held
        assert HubWindows(sandbox.daemon_socket).sessions() == {fresh}

        second.stop()
        assert wait_until(lambda: fresh not in windows.sessions(), _WINDOWS_SHOWN_S)
        assert windows.sessions() == held, "the second stop closed windows"
    finally:
        reap_all(daemons)


def test_a_second_hub_leaves_the_first_hubs_files(
    sandbox: Sandbox, hub: HubProcess
) -> None:
    state = sandbox.home / ".punt-labs" / "lux"
    published = (state / "hub.port").read_text(), (state / "hub.pid").read_text()
    port = _free_port()
    second = HubProcess(sandbox, {}, port=port, label="hub-second")
    try:
        second.wait_serving(port)
        # The port is bound before the files are written; a clean stop waits for
        # startup to finish.
    finally:
        second.stop()
    assert (state / "hub.port").is_file(), "the second Hub removed the port file"
    assert (state / "hub.pid").is_file(), "the second Hub removed the pid file"
    now = (state / "hub.port").read_text(), (state / "hub.pid").read_text()
    assert now == published
    log = (state / "logs" / "lux.log").read_text()
    assert log.count("another Hub is running") == 1


def test_a_hub_replaces_the_files_a_killed_hub_left(sandbox: Sandbox) -> None:
    state = sandbox.home / ".punt-labs" / "lux"
    crashed = HubProcess.with_production_grace(sandbox)
    crashed.wait_listening()
    crashed.kill()
    assert (state / "hub.port").is_file(), "a killed Hub removes nothing"
    # The system has given the dead Hub's pid to a program that is not a Hub.
    (state / "hub.pid").write_text(str(os.getpid()))
    port = _free_port()
    restarted = HubProcess(sandbox, {}, port=port, label="hub-restarted")
    try:
        assert wait_until(
            lambda: (state / "hub.pid").read_text() == str(restarted.pid),
            _WINDOWS_SHOWN_S,
        ), "the new Hub did not publish over the dead one's files"
        assert (state / "hub.port").read_text() == str(port)
    finally:
        restarted.stop()
