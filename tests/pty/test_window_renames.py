"""A renamed session's window is shown again, and only when it must be."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

from punt_lux.pty.daemon_exchange import DaemonExchange
from punt_lux.pty.listed_session import ListedSession
from punt_lux.pty.session_watch import SessionWatch
from punt_lux.pty.sync_plan import SyncPlan
from punt_lux.pty.terminal_keeper import TerminalKeeper
from punt_lux.pty.terminal_windows import TerminalWindows
from punt_lux.wire.stream.session_events import SessionEvent
from tests.pty.stub_hub import StubHub

if TYPE_CHECKING:
    import pytest


def _named(label: str) -> ListedSession:
    return ListedSession("t0.1", label, "running")


def _relabel(hub: StubHub, *labels: str, quarantine: bool = False) -> None:
    """Open a window as ``labels[0]``, then reconcile and show each later one."""
    windows = TerminalWindows(hub.clients)

    async def scenario() -> None:
        await windows.open(_named(labels[0]))
        if quarantine:
            hub.quarantine("terminal-t0.1")
        for label in labels[1:]:
            await windows.refresh()
            await windows.open(_named(label))

    asyncio.run(scenario())


def test_a_renamed_session_retitles_its_window() -> None:
    hub = StubHub()
    _relabel(hub, "Terminal 1", "vim")
    assert hub.scenes["terminal-t0.1"].title == "vim"


def test_a_window_whose_title_matches_is_not_sent_again() -> None:
    hub = StubHub()
    _relabel(hub, "vim", "vim", "vim")
    assert hub.shows == ["terminal-t0.1"]


def test_a_quarantined_window_is_never_shown_again() -> None:
    hub = StubHub()
    _relabel(hub, "Terminal 1", "vim", quarantine=True)
    assert hub.shows == ["terminal-t0.1"]


def test_a_reconcile_reopens_a_window_titled_otherwise() -> None:
    plan = SyncPlan.reconcile(
        {"t0.1": "Terminal 1"},
        [SessionEvent("renamed", "t0.1", "vim")],
        {"t0.1": "Terminal 1"},
    )
    assert [(s.session, s.label) for s in plan.opened] == [("t0.1", "vim")]
    assert plan.closed == ()


def test_a_renamed_event_round_trips() -> None:
    event = SessionEvent("renamed", "t0.1", "vim")
    assert SessionEvent.decode(event.encode()) == event


def test_the_keeper_leaves_a_window_quarantined_since_its_last_look(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hub = StubHub()
    pending: list[SessionEvent] = []
    looks: list[int] = []

    def events(_timeout: float) -> list[SessionEvent]:
        time.sleep(0.01)
        sent = list(pending)
        pending.clear()
        looks.append(len(sent))
        return sent

    watch = SimpleNamespace(
        listing=lambda: SimpleNamespace(live={"t0.1": "Terminal 1"}),
        drain=list,
        events=events,
        close=lambda: None,
    )
    monkeypatch.setattr(SessionWatch, "open", MagicMock(return_value=watch))
    keeper = TerminalKeeper(
        DaemonExchange(Path("unused")), TerminalWindows(hub.clients)
    )

    async def scenario() -> list[str]:
        task = asyncio.create_task(keeper.serve())
        async with asyncio.timeout(10):
            while not looks:
                await asyncio.sleep(0.01)
            hub.quarantine("terminal-t0.1")
            pending.append(SessionEvent("renamed", "t0.1", "vim"))
            while 1 not in looks or looks[-1] != 0:
                await asyncio.sleep(0.01)
        shows = hub.shows
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return shows

    assert asyncio.run(scenario()) == ["terminal-t0.1"]
