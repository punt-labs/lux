"""Replay of the terminal model's swap trace (docs/terminal_lifecycle.tex, I2).

Two terminals; one ends; a third starts; the Display reconnects. In the swap
variant of the model names are reusable and a resume attaches by name alone, so
the ended terminal's window comes back showing a different shell. The guard is
that a session id is never reused: a window naming the ended terminal is refused
and neither survivor's window exchanges content with another.
"""

from __future__ import annotations

import shlex
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest

pytest.importorskip("pyghostty")
pytest.importorskip("imgui_bundle")

from punt_lux.display.terminal.remote_phase import RemotePhase
from punt_lux.display.terminal.remote_pool import RemotePool
from punt_lux.terminal.snapshot import snapshot_version
from punt_lux.wire.stream.control import WIRE_VERSION
from punt_lux.wire.stream.hello import HelloRequest
from punt_lux.wire.stream.replies import SuccessReply
from punt_lux.wire.stream.session_requests import KillRequest
from tests.pty.launchers import Launch
from tests.pty.wire_client import WireClient

pytestmark = pytest.mark.integration

_CODE = "import sys,time; print('SHELL-{tag}',flush=True); time.sleep(60)"


def _program(tag: str) -> str:
    return shlex.join([sys.executable, "-u", "-c", _CODE.format(tag=tag)])


def _pump_until(pool: RemotePool, check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        pool.pump()
        if check():
            return
        time.sleep(0.005)
    pytest.fail("Display replica did not reach the expected state")


def _kill(daemon: Path, name: str) -> None:
    client = WireClient(daemon)
    try:
        client.request(HelloRequest(1, WIRE_VERSION, snapshot_version()))
        assert isinstance(client.request(KillRequest(2, name)), SuccessReply)
    finally:
        client.close()


def test_swap_trace_windows_do_not_exchange_content_after_reconnect(
    daemon: Path, launch: Launch
) -> None:
    ended = launch.session(_program("ENDED"))
    kept = launch.session(_program("KEPT"))
    first = RemotePool(daemon)
    try:
        windows = {name: first.get(name, "") for name in (ended, kept)}
        _pump_until(
            first, lambda: all(w.phase is RemotePhase.READY for w in windows.values())
        )
    finally:
        first.close()
    _kill(daemon, ended)
    fresh = launch.session(_program("FRESH"))
    assert fresh not in (ended, kept), "a session id was reused"
    second = RemotePool(daemon)
    try:
        stale = second.get(ended, "")  # the scene still names the ended shell
        survivor = second.get(kept, "")
        newcomer = second.get(fresh, "")
        _pump_until(
            second,
            lambda: (
                stale.phase is RemotePhase.FAILED
                and "SHELL-KEPT" in survivor.view.term.text()
                and "SHELL-FRESH" in newcomer.view.term.text()
            ),
        )
        assert "unknown session" in stale.status
        assert "SHELL-FRESH" not in stale.view.term.text()
        assert "SHELL-KEPT" in survivor.view.term.text()
        assert "SHELL-FRESH" not in survivor.view.term.text()
        assert "SHELL-FRESH" in newcomer.view.term.text()
        assert "SHELL-KEPT" not in newcomer.view.term.text()
    finally:
        second.close()
