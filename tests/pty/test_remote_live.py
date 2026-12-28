"""The Display-side replica pool leaves the daemon-owned program running."""

from __future__ import annotations

import shlex
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

pytest.importorskip("pyghostty")
pytest.importorskip("imgui_bundle")

from punt_lux.display.terminal.remote_phase import RemotePhase
from punt_lux.terminal.snapshot import snapshot_version
from punt_lux.wire.stream.control import WIRE_VERSION
from punt_lux.wire.stream.hello import HelloRequest
from punt_lux.wire.stream.replies import SuccessReply
from punt_lux.wire.stream.session_requests import KillRequest, ListRequest
from tests.pty.launchers import Launch
from tests.pty.terminal_rig import TerminalRig
from tests.pty.test_hub_terminal_relay_integration import running_hub
from tests.pty.tunnel_display import TunnelDisplay
from tests.pty.wire_client import WireClient

pytestmark = pytest.mark.integration


@pytest.fixture
def hub_relay(daemon: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TunnelDisplay]:
    with running_hub(daemon) as (paths, _, display):
        monkeypatch.setenv("HOME", str(paths.dir.parent.parent))
        monkeypatch.setenv("LUX_PTY_SOCKET", str(daemon))
        yield display


class PoolWait:
    @staticmethod
    def until(pool: TerminalRig, condition: Callable[[], bool]) -> None:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            pool.pump()
            if condition():
                return
            time.sleep(0.005)
        pytest.fail("Display replica did not reach expected state")

    @staticmethod
    def pid(path: Path) -> object:
        client = WireClient(path)
        try:
            assert isinstance(
                client.request(HelloRequest(1, WIRE_VERSION, snapshot_version())),
                SuccessReply,
            )
            reply = client.request(ListRequest(2))
            assert isinstance(reply, SuccessReply)
            sessions = reply.result["sessions"]
            assert isinstance(sessions, list)
            return sessions[0]["pid"]
        finally:
            client.close()


def test_new_replica_pool_reattaches_to_the_same_process_and_screen(
    daemon: Path, launch: Launch, hub_relay: TunnelDisplay
) -> None:
    code = (
        "import sys; print('READY',flush=True); "
        "line=sys.stdin.readline(); print('ECHO:'+line.strip(),flush=True); "
        "sys.stdin.readline()"
    )
    name = launch.session(shlex.join([sys.executable, "-u", "-c", code]))
    first = TerminalRig(hub_relay)
    try:
        session = first.get(name)
        PoolWait.until(
            first,
            lambda: (
                session.phase is RemotePhase.READY
                and "READY" in session.view.term.text()
            ),
        )
        original_pid = PoolWait.pid(daemon)
        session.write(b"hello\n")
        PoolWait.until(first, lambda: "ECHO:hello" in session.view.term.text())
    finally:
        first.close()
    time.sleep(0.05)
    second = TerminalRig(hub_relay, restarted=True)
    try:
        session = second.get(name)
        PoolWait.until(second, lambda: session.phase is RemotePhase.READY)
        assert PoolWait.pid(daemon) == original_pid
        assert "ECHO:hello" in session.view.term.text()
    finally:
        second.close()
    client = WireClient(daemon)
    try:
        client.request(HelloRequest(1, WIRE_VERSION, snapshot_version()))
        assert isinstance(client.request(KillRequest(2, name)), SuccessReply)
    finally:
        client.close()


def test_exited_program_is_removed_and_a_new_replica_is_refused(
    daemon: Path, launch: Launch, hub_relay: TunnelDisplay
) -> None:
    code = "import sys; sys.stdin.readline(); print('finished')"
    name = launch.session(shlex.join([sys.executable, "-u", "-c", code]))
    first = TerminalRig(hub_relay)
    try:
        session = first.get(name)
        PoolWait.until(first, lambda: session.phase is RemotePhase.READY)
        session.write(b"go\n")
        PoolWait.until(first, lambda: session.phase is RemotePhase.EXITED)
        assert "finished" in session.view.term.text()
    finally:
        first.close()
    second = TerminalRig(hub_relay, restarted=True)
    try:
        replica = second.get(name)
        PoolWait.until(second, lambda: replica.phase is RemotePhase.FAILED)
        assert "unknown session" in replica.status
    finally:
        second.close()
    client = WireClient(daemon)
    try:
        client.request(HelloRequest(1, WIRE_VERSION, snapshot_version()))
        deadline = time.monotonic() + 5
        sessions: object = None
        while sessions != [] and time.monotonic() < deadline:
            reply = client.request(ListRequest(2))
            assert isinstance(reply, SuccessReply)
            sessions = reply.result["sessions"]
            time.sleep(0.01)
        assert sessions == []  # reaped, and nothing was respawned
    finally:
        client.close()


def test_shell_resize_and_final_input_survive_release_and_reattach(
    launch: Launch, hub_relay: TunnelDisplay
) -> None:
    name = launch.session("/bin/sh -i")
    first = TerminalRig(hub_relay)
    try:
        session = first.get(name)
        PoolWait.until(first, lambda: session.phase is RemotePhase.READY)
        session.write(b"printf 'relay-%s\\n' \"$((19+23))\"\r")
        PoolWait.until(first, lambda: "relay-42" in session.view.term.text())

        session.resize(100, 30)
        PoolWait.until(first, lambda: session.view.term.size == (100, 30))
        assert "relay-42" in session.view.term.text()

        session.write(b"printf 'final-%s\\n' \"$(stty size)\"\r")
        first.retain_only(set())
        first.pump()
        assert session.phase is RemotePhase.CLOSED
    finally:
        first.close()

    second = TerminalRig(hub_relay, restarted=True)
    try:
        session = second.get(name)
        PoolWait.until(
            second,
            lambda: (
                session.phase is RemotePhase.READY
                and "final-30 100" in session.view.term.text()
            ),
        )
        assert "relay-42" in session.view.term.text()
    finally:
        second.close()
