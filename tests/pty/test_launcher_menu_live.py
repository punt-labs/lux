"""The daemon lists its launchers and tells watchers when the list changes."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.daemon_exchange import DaemonExchange, SessionRefusedError
from punt_lux.pty.launcher_menu import LauncherMenu
from punt_lux.pty.menu_clients import TerminalClients
from punt_lux.pty.session_watch import SessionWatch
from punt_lux.wire.stream.launcher_callback import LauncherCallback
from punt_lux.wire.stream.launcher_changes import (
    LauncherAddRequest,
    LauncherRemoveRequest,
)
from punt_lux.wire.stream.launcher_requests import LauncherListing, LauncherListRequest
from punt_lux.wire.stream.new_request import NewRequest
from punt_lux.wire.stream.session_events import LaunchersChanged
from punt_lux.wire.stream.session_requests import ListRequest

pytestmark = pytest.mark.integration


def test_an_edit_reaches_a_watcher_and_the_listing(
    daemon: Path, terminals_file: Path
) -> None:
    exchange = DaemonExchange(daemon)
    watch = SessionWatch.open(exchange)
    try:
        terminals_file.write_text('[[launcher]]\nname = "htop"\ncommand = "htop"\n')
        assert watch.events(3.0) == [LaunchersChanged()]
        reply = exchange.ask(LauncherListRequest(2))
        assert LauncherListing.from_result(reply.result).names == ("htop",)
    finally:
        watch.close()


def test_a_change_of_list_or_problems_is_announced_once(
    daemon: Path, terminals_file: Path
) -> None:
    listed = '[[launcher]]\nname = "htop"\ncommand = "htop"\n'
    watch = SessionWatch.open(DaemonExchange(daemon))
    try:
        terminals_file.write_text(listed)
        assert watch.events(3.0) == [LaunchersChanged()]
        assert watch.events(2.5) == []  # several looks later
        terminals_file.write_text(listed + '[[launcher]]\ncommand = "nameless"\n')
        assert watch.events(3.0) == [LaunchersChanged()]
        assert watch.events(2.5) == []
    finally:
        watch.close()


def test_a_click_on_a_removed_entry_is_not_found_and_starts_nothing(
    daemon: Path, terminals_file: Path
) -> None:
    exchange = DaemonExchange(daemon)
    clients = MagicMock(spec=TerminalClients)
    clients.client.return_value.scene.show = AsyncMock(return_value=None)
    menu = LauncherMenu(clients, exchange)

    with pytest.raises(SessionRefusedError) as refused:
        asyncio.run(menu.clicked("launcher:gone"))

    assert refused.value.code == "not_found"
    assert exchange.ask(ListRequest(3)).result["sessions"] == []


def test_a_refused_name_leaves_its_retry_token_unused(daemon: Path) -> None:
    exchange = DaemonExchange(daemon)
    with pytest.raises(SessionRefusedError) as refused:
        exchange.ask(NewRequest(2, launcher="nope", token="retry-1"))
    assert refused.value.code == "not_found"

    reply = exchange.ask(NewRequest(3, token="retry-1"))

    assert reply.result["session"]


def test_the_menu_follows_an_add_and_a_remove(
    daemon: Path, terminals_file: Path
) -> None:
    terminals_file.write_text("allow_runtime_launchers = true\n")
    exchange = DaemonExchange(daemon)
    clients = MagicMock(spec=TerminalClients)
    callbacks = clients.client.return_value.callback
    callbacks.register = AsyncMock(return_value=None)
    callbacks.unregister = AsyncMock(return_value=None)
    clients.client.return_value.scene.ls = AsyncMock(return_value=MagicMock(scenes=[]))
    menu = LauncherMenu(clients, exchange)

    exchange.ask(LauncherAddRequest(2, "naps", "sleep 30"))
    asyncio.run(menu.publish())
    entry = "launcher:" + LauncherCallback.key("naps", "", "")
    callbacks.register.assert_any_await(entry, "naps (added)")
    exchange.ask(LauncherRemoveRequest(3, "naps"))
    asyncio.run(menu.publish())

    callbacks.unregister.assert_awaited_once_with(entry)
