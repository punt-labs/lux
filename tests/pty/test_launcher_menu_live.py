"""The daemon lists its launchers and tells watchers when the list changes."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.daemon_exchange import DaemonExchange
from punt_lux.pty.session_watch import SessionWatch
from punt_lux.wire.stream.launcher_requests import LauncherListing, LauncherListRequest
from punt_lux.wire.stream.session_events import LaunchersChanged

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
