"""One Display holds terminals on two Hubs, each with its own daemon."""

from __future__ import annotations

import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from socket import socket
from typing import Self
from unittest.mock import MagicMock

import pytest

pytest.importorskip("pyghostty")
pytest.importorskip("imgui_bundle")

from punt_lux.display.connection.link_arrivals import HubTerminalArrival
from punt_lux.display.connection.outbox_applier import OutboxApplier
from punt_lux.display.connection.terminal_links import TerminalLinks
from punt_lux.display.handoff import Handoff
from punt_lux.display.terminal.remote_phase import RemotePhase
from punt_lux.display.terminal.remote_pools import RemotePools
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from tests.pty.conftest import running_daemon
from tests.pty.launchers import Launch, LauncherTable
from tests.pty.running_display import RunningDisplay
from tests.pty.test_hub_terminal_relay_integration import running_hub
from tests.pty.tunnel_display import TunnelDisplay

pytestmark = pytest.mark.integration

_LOCAL = HubId("pembroke", 1)
_REMOTE = HubId("okinos", 2)


class _Display:
    """The Display's terminal half, with one tunnel source per Hub."""

    _handoff: Handoff
    _pools: RemotePools
    _links: TerminalLinks
    _applier: OutboxApplier
    _sources: dict[HubId, TunnelDisplay]
    _offered: dict[HubId, socket]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._handoff = Handoff.detached()
        self._pools = RemotePools(self._handoff, RunningDisplay.pauses())
        self._pools.wear("dark")
        self._links = TerminalLinks(
            self._handoff.inbox, lambda hub: hub in self._sources
        )
        self._applier = OutboxApplier(
            outbox=self._handoff.outbox,
            inbox=self._handoff.inbox,
            send=lambda _generation, _message, _now: None,
            offer=lambda _item, _now: (),
            terminal=self._links,
            screenshots=MagicMock(),
        )
        self._sources, self._offered = {}, {}
        return self

    @property
    def pools(self) -> RemotePools:
        return self._pools

    @property
    def held(self) -> tuple[set[HubId], set[HubId]]:
        """The Hubs that still have a link, and those that still have a pool."""
        return set(self._links._links), set(self._pools._pools)

    def connect(self, hub: HubId, source: TunnelDisplay) -> None:
        self._sources[hub] = source

    def disconnect(self, hub: HubId) -> None:
        del self._sources[hub]

    def pump_until(self, condition: Callable[[], bool]) -> None:
        deadline = time.monotonic() + 10
        while not condition():
            assert time.monotonic() < deadline, "the Display did not reach the state"
            self._pump()
            time.sleep(0.005)

    def close(self) -> None:
        self._pools.close()
        self._applier.apply(0.0)
        self._links.close()

    def _pump(self) -> None:
        self._applier.apply(0.0)
        for hub, source in self._sources.items():
            held = self._offered.get(hub)
            if (held is None or held.fileno() == -1) and (stream := source.poll()):
                self._offered[hub] = stream
                self._links.offer(hub, stream)
        self._links.serve()
        for arrival in self._handoff.drain():
            assert isinstance(arrival, HubTerminalArrival)
            self._pools.apply(arrival)
        self._applier.apply(0.0)


def _shell(daemon: Path) -> str:
    table = LauncherTable(daemon.parent.parent / "launchers.json")
    return Launch(daemon, table).session("/bin/sh -i")


def _run_and_restart(display: _Display, daemon: Path, terminal: HubScopedKey) -> None:
    """Use ``terminal`` through a Hub of its identity, then stop that Hub."""
    marker = f"run-{terminal.hub.pid}"
    with running_hub(daemon) as (_, _, streams):
        display.connect(terminal.hub, streams)
        there = display.pools.get(terminal)
        display.pump_until(lambda: there.phase is RemotePhase.READY)
        there.write(f"echo {marker}\r".encode())
        display.pump_until(lambda: marker in there.view.term.text())
        display.disconnect(terminal.hub)
    display.pump_until(lambda: "okinos" in there.status)


def test_each_terminal_runs_on_its_own_hub_and_survives_the_other_restarting() -> None:
    with (
        tempfile.TemporaryDirectory(prefix="lxpty-", dir="/tmp") as local_root,
        tempfile.TemporaryDirectory(prefix="lxpty-", dir="/tmp") as remote_root,
        running_daemon(Path(local_root)) as local_daemon,
        running_daemon(Path(remote_root)) as remote_daemon,
    ):
        local = HubScopedKey(_LOCAL, _shell(local_daemon))
        remote = HubScopedKey(_REMOTE, _shell(remote_daemon))
        display = _Display()
        try:
            with running_hub(local_daemon) as (_, _, local_streams):
                display.connect(_LOCAL, local_streams)
                with running_hub(remote_daemon) as (_, _, remote_streams):
                    display.connect(_REMOTE, remote_streams)
                    here = display.pools.get(local)
                    there = display.pools.get(remote)
                    display.pump_until(
                        lambda: here.phase is there.phase is RemotePhase.READY
                    )
                    here.write(b"mark=local; echo on-$mark\r")
                    there.write(b"mark=remote; echo on-$mark\r")
                    display.pump_until(
                        lambda: (
                            "on-local" in here.view.term.text()
                            and "on-remote" in there.view.term.text()
                        )
                    )
                    assert "on-remote" not in here.view.term.text()
                    assert "on-local" not in there.view.term.text()
                    display.disconnect(_REMOTE)

                display.pump_until(lambda: "okinos" in there.status)
                here.write(b"echo still-$mark\r")
                display.pump_until(lambda: "still-local" in here.view.term.text())
                assert "pembroke" not in there.status

                with running_hub(remote_daemon) as (_, _, restarted):
                    display.connect(_REMOTE, restarted)
                    display.pump_until(lambda: there.phase is RemotePhase.READY)
                    there.write(b"echo again-$mark\r")  # the same shell's variable
                    display.pump_until(lambda: "again-remote" in there.view.term.text())
                    display.disconnect(_REMOTE)
                display.disconnect(_LOCAL)
        finally:
            display.close()


def test_restarted_hubs_leave_no_state_while_the_other_keeps_its_shell() -> None:
    with (
        tempfile.TemporaryDirectory(prefix="lxpty-", dir="/tmp") as local_root,
        tempfile.TemporaryDirectory(prefix="lxpty-", dir="/tmp") as remote_root,
        running_daemon(Path(local_root)) as local_daemon,
        running_daemon(Path(remote_root)) as remote_daemon,
    ):
        local = HubScopedKey(_LOCAL, _shell(local_daemon))
        session = _shell(remote_daemon)
        display = _Display()
        try:
            with running_hub(local_daemon) as (_, _, local_streams):
                display.connect(_LOCAL, local_streams)
                here = display.pools.get(local)
                display.pump_until(lambda: here.phase is RemotePhase.READY)
                here.write(b"mark=local\r")
                for pid in range(2, 5):
                    hub = HubId("okinos", pid)  # a restarted Hub is a new identity
                    terminal = HubScopedKey(hub, session)
                    _run_and_restart(display, remote_daemon, terminal)
                    display.pools.retain_only((local,))
                    display.pump_until(lambda: display.held == ({_LOCAL}, {_LOCAL}))
                here.write(b"echo still-$mark\r")
                display.pump_until(lambda: "still-local" in here.view.term.text())
                display.disconnect(_LOCAL)
        finally:
            display.close()


def test_a_session_of_one_hub_is_refused_by_the_other_which_is_named() -> None:
    with (
        tempfile.TemporaryDirectory(prefix="lxpty-", dir="/tmp") as local_root,
        tempfile.TemporaryDirectory(prefix="lxpty-", dir="/tmp") as remote_root,
        running_daemon(Path(local_root)) as local_daemon,
        running_daemon(Path(remote_root)) as remote_daemon,
    ):
        session = _shell(remote_daemon)
        display = _Display()
        try:
            with running_hub(local_daemon) as (_, _, streams):
                display.connect(_LOCAL, streams)
                wrong = display.pools.get(HubScopedKey(_LOCAL, session))
                display.pump_until(lambda: wrong.phase is RemotePhase.FAILED)
                assert wrong.headline == (
                    f"Terminal {session} on pembroke: failed: unknown session {session}"
                )
                display.disconnect(_LOCAL)
        finally:
            display.close()
