"""A terminal window's close button asks the helper, which ends that shell."""

from __future__ import annotations

import asyncio
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest

pytest.importorskip("pyghostty")

from punt_lux.client.end_server import EndServer
from punt_lux.pty.daemon_exchange import DaemonExchange
from punt_lux.pty.menu_listener import TerminalMenu
from punt_lux.pty.session_listing import SessionListing
from punt_lux.pty.terminal_ends import TerminalEnds
from punt_lux.pty.window_remover import WindowRemover
from punt_lux.wire.stream.session_requests import ListRequest
from tests.pty.launchers import Launch
from tests.pty.stub_hub import StubHub

pytestmark = pytest.mark.integration


async def _until(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 10
    while not check():
        assert time.monotonic() < deadline, "condition not reached"
        await asyncio.sleep(0.05)


def _hub(daemon: Path) -> StubHub:
    """A Hub whose owner is a helper that ends shells on this daemon."""
    return StubHub(EndServer(TerminalEnds(DaemonExchange(daemon), WindowRemover()).end))


def _running(daemon: Path) -> set[str]:
    reply = DaemonExchange(daemon).ask(ListRequest(2))
    return set(SessionListing.from_result(reply.result).running)


def test_a_terminal_window_is_owned_and_ended_by_its_owner(
    daemon: Path, launch: Launch
) -> None:
    launch.session("sleep 60")
    hub = _hub(daemon)
    menu = TerminalMenu(hub.clients, DaemonExchange(daemon))

    async def scenario() -> tuple[str, str]:
        task = asyncio.create_task(menu.serve())
        try:
            await _until(lambda: len(hub.scenes) == 1)
            (request,) = hub.scenes.values()
            assert request.frame is not None
            return request.frame.lifetime, request.frame.end_action
        finally:
            task.cancel()

    assert asyncio.run(scenario()) == ("owned", "owner")


def test_closing_one_window_ends_that_shell_and_leaves_the_others(
    daemon: Path, launch: Launch
) -> None:
    stays = [launch.session("sleep 60") for _ in range(2)]
    leaves = launch.session("sleep 60")
    hub = _hub(daemon)
    menu = TerminalMenu(hub.clients, DaemonExchange(daemon))

    async def scenario() -> None:
        task = asyncio.create_task(menu.serve())
        try:
            await _until(lambda: len(hub.scenes) == 3)
            await hub.press_close(f"terminal-{leaves}")
            await _until(lambda: leaves not in _running(daemon))
            await _until(lambda: f"terminal-{leaves}" not in hub.scenes)
        finally:
            task.cancel()

    asyncio.run(scenario())
    assert _running(daemon) == set(stays)


def test_an_end_for_a_shell_that_already_ended_is_accepted(
    daemon: Path, launch: Launch
) -> None:
    gone = launch.session(f'{sys.executable} -c "pass"')
    hub = _hub(daemon)
    menu = TerminalMenu(hub.clients, DaemonExchange(daemon))

    async def scenario() -> None:
        task = asyncio.create_task(menu.serve())
        try:
            await _until(lambda: gone not in _running(daemon))
            await hub.press_close(f"terminal-{gone}")  # must not raise
        finally:
            task.cancel()

    asyncio.run(scenario())


def test_an_owed_end_delivered_on_reconnect_ends_the_shell(
    daemon: Path, launch: Launch
) -> None:
    owed = launch.session("sleep 60")
    stays = launch.session("sleep 60")
    hub = _hub(daemon)
    menu = TerminalMenu(hub.clients, DaemonExchange(daemon))

    async def scenario() -> None:
        task = asyncio.create_task(menu.serve())
        try:
            await _until(lambda: len(hub.scenes) == 2)
            await hub.deliver_owed(f"terminal-{owed}")
            await _until(lambda: owed not in _running(daemon))
        finally:
            task.cancel()

    asyncio.run(scenario())
    assert _running(daemon) == {stays}


def test_the_keeper_keeps_its_watch_after_an_owed_end(
    daemon: Path, launch: Launch, caplog: pytest.LogCaptureFixture
) -> None:
    owed = launch.session("sleep 60")
    hub = _hub(daemon)
    menu = TerminalMenu(hub.clients, DaemonExchange(daemon))

    async def scenario() -> None:
        task = asyncio.create_task(menu.serve())
        try:
            await _until(lambda: len(hub.scenes) == 1)
            await hub.deliver_owed(f"terminal-{owed}")
            await _until(lambda: owed not in _running(daemon))
            later = launch.session("sleep 60")
            await _until(lambda: f"terminal-{later}" in hub.scenes)
        finally:
            task.cancel()

    with caplog.at_level("WARNING"):
        asyncio.run(scenario())
    assert "watch lost" not in caplog.text
