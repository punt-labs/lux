"""A Display reconnect keeps every running terminal attached, screens intact.

Real daemon, real helper (``TerminalMenu``) and real Display-side pool
(``RemotePool``); only the Hub is the in-memory stand-in.
"""

from __future__ import annotations

import asyncio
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
from punt_lux.pty.daemon_exchange import DaemonExchange
from punt_lux.pty.menu_listener import TerminalMenu
from tests.pty.launchers import Launch
from tests.pty.stub_hub import StubHub

pytestmark = pytest.mark.integration

_CODE = (
    "import sys; print('READY-{tag}',flush=True)\n"
    "for line in sys.stdin: print('ECHO-{tag}:'+line.strip(),flush=True)"
)


def _program(tag: str) -> str:
    return shlex.join([sys.executable, "-u", "-c", _CODE.format(tag=tag)])


async def _until(check: Callable[[], bool], pool: RemotePool | None = None) -> None:
    deadline = time.monotonic() + 15
    while not check():
        assert time.monotonic() < deadline, "condition not reached"
        if pool is not None:
            pool.pump()
        await asyncio.sleep(0.01)


def test_display_reconnect_keeps_three_running_terminals_attached(
    daemon: Path, launch: Launch
) -> None:
    tags = {launch.session(_program(tag)): tag for tag in ("ALPHA", "BRAVO", "CHARLIE")}
    hub = StubHub()
    menu = TerminalMenu(hub.clients, DaemonExchange(daemon))

    async def scenario() -> None:
        task = asyncio.create_task(menu.serve())
        try:
            await _until(lambda: len(hub.scenes) == 3)
            assert {s.removeprefix("terminal-") for s in hub.scenes} == set(tags)
            shows = len(hub.shows)
            first = RemotePool(daemon)
            try:
                replicas = {name: first.get(name, "") for name in tags}
                await _until(
                    lambda: all(
                        r.phase is RemotePhase.READY
                        and f"READY-{tags[n]}" in r.view.term.text()
                        for n, r in replicas.items()
                    ),
                    first,
                )
                for name, replica in replicas.items():
                    replica.write(f"typed-{tags[name]}\n".encode())
                await _until(
                    lambda: all(
                        f"ECHO-{tags[n]}:typed-{tags[n]}" in r.view.term.text()
                        for n, r in replicas.items()
                    ),
                    first,
                )
            finally:
                first.close()  # the Display goes away and comes back
            second = RemotePool(daemon)
            try:
                again = {name: second.get(name, "") for name in tags}
                await _until(
                    lambda: all(r.phase is RemotePhase.READY for r in again.values()),
                    second,
                )
                for name, replica in again.items():
                    screen = replica.view.term.text()
                    assert f"READY-{tags[name]}" in screen
                    assert f"ECHO-{tags[name]}:typed-{tags[name]}" in screen
                    for other in set(tags.values()) - {tags[name]}:
                        assert other not in screen
                assert len(hub.shows) == shows, "the helper re-created a window"
                assert len(hub.scenes) == 3
            finally:
                second.close()
        finally:
            task.cancel()

    asyncio.run(scenario())
