"""Windows are shown one per session, removed alone, and failures name the session."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from punt_lux.pty.daemon_exchange import DaemonExchange
from punt_lux.pty.listed_session import ListedSession
from punt_lux.pty.sync_plan import SyncPlan
from punt_lux.pty.terminal_keeper import TerminalKeeper
from punt_lux.pty.terminal_windows import TerminalWindows, WindowRefusedError
from punt_lux.wire.operations import Cleared, OpError
from tests.pty.stub_hub import StubHub


def _session(name: str) -> ListedSession:
    return ListedSession(name, f"label-{name}", "running")


def test_each_session_opens_its_own_scene_and_titled_frame() -> None:
    hub = StubHub()
    windows = TerminalWindows(hub.clients)

    async def scenario() -> None:
        for name in ("t0.1", "t0.2", "t0.3"):
            await windows.open(_session(name))

    asyncio.run(scenario())
    assert sorted(hub.scenes) == ["terminal-t0.1", "terminal-t0.2", "terminal-t0.3"]
    assert hub.scenes["terminal-t0.2"].title == "label-t0.2"


def test_closing_one_window_leaves_the_others() -> None:
    hub = StubHub()
    windows = TerminalWindows(hub.clients)

    async def scenario() -> None:
        await windows.open(_session("t0.1"))
        await windows.open(_session("t0.2"))
        await windows.close("t0.1")

    asyncio.run(scenario())
    assert sorted(hub.scenes) == ["terminal-t0.2"]


def test_refresh_reads_the_windows_the_hub_holds_not_memory() -> None:
    hub = StubHub()
    windows = TerminalWindows(hub.clients)

    async def scenario() -> None:
        await windows.open(_session("t0.1"))
        hub.come_up(lose_scenes=True)
        await windows.refresh()

    asyncio.run(scenario())
    assert windows.shown == frozenset()


def test_an_unreachable_hub_is_a_window_failure_naming_the_session() -> None:
    hub = StubHub()
    hub.go_down()
    windows = TerminalWindows(hub.clients)
    with pytest.raises(WindowRefusedError, match=r"t0\.4"):
        asyncio.run(windows.open(_session("t0.4")))


def test_a_refused_scene_is_a_window_failure_naming_the_session() -> None:
    hub = StubHub()
    hub.refuse("no room")
    windows = TerminalWindows(hub.clients)
    with pytest.raises(WindowRefusedError, match=r"t0\.4.*no room"):
        asyncio.run(windows.open(_session("t0.4")))
    assert windows.shown == frozenset()


def test_one_refused_window_does_not_stop_the_others_opening() -> None:
    hub = StubHub()
    hub.refuse_scene("terminal-t0.1", "no room")
    windows = TerminalWindows(hub.clients)
    plan = SyncPlan((_session("t0.1"), _session("t0.2"), _session("t0.3")), ())
    with pytest.raises(WindowRefusedError, match=r"t0\.1.*no room"):
        asyncio.run(windows.apply(plan))
    assert windows.shown == frozenset({"t0.2", "t0.3"})


def test_a_quarantined_window_stays_shown_and_is_not_published_again() -> None:
    # Publishing the same scene again resets the Hub's crash tally and so ends
    # the quarantine; the keeper must leave a quarantined window alone.
    hub = StubHub()
    windows = TerminalWindows(hub.clients)

    async def scenario() -> None:
        await windows.open(_session("t0.1"))
        hub.quarantine("terminal-t0.1")
        await windows.refresh()
        await windows.open(_session("t0.1"))

    asyncio.run(scenario())
    assert windows.shown == frozenset({"t0.1"})
    assert hub.shows == ["terminal-t0.1"]


def test_a_quarantined_window_is_cleared_when_its_session_ends() -> None:
    hub = StubHub()
    windows = TerminalWindows(hub.clients)

    async def scenario() -> None:
        await windows.open(_session("t0.1"))
        hub.quarantine("terminal-t0.1")
        await windows.refresh()
        await windows.close("t0.1")

    asyncio.run(scenario())
    assert hub.scenes == {}


def test_clear_removes_every_window_this_helper_shows() -> None:
    hub = StubHub()
    windows = TerminalWindows(hub.clients)

    async def scenario() -> None:
        await windows.open(_session("t0.1"))
        await windows.open(_session("t0.2"))
        await windows.clear()

    asyncio.run(scenario())
    assert hub.scenes == {}
    assert windows.shown == frozenset()


def test_shutdown_starts_other_closes_while_one_is_pending(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hub = StubHub()
    windows = TerminalWindows(hub.clients)
    clear = hub.clear
    started = asyncio.Event()
    release = asyncio.Event()

    async def delayed(scene_id: str) -> Cleared | OpError:
        if scene_id == "terminal-t0.1":
            started.set()
            await release.wait()
        return await clear(scene_id)

    async def scenario() -> None:
        await windows.open(_session("t0.1"))
        await windows.open(_session("t0.2"))
        monkeypatch.setattr(hub, "clear", delayed)
        shutdown = asyncio.create_task(windows.clear())
        try:
            await asyncio.wait_for(started.wait(), 3)
            assert sorted(hub.scenes) == ["terminal-t0.1"]
        finally:
            release.set()
            await shutdown

    asyncio.run(scenario())
    assert not hub.scenes


def test_shutdown_reports_refused_and_unfinished_removals(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    hub = StubHub()
    windows = TerminalWindows(hub.clients)
    keeper = TerminalKeeper(DaemonExchange(Path("unused")), windows)
    clear = hub.clear

    async def mixed(scene_id: str) -> Cleared | OpError:
        if scene_id == "terminal-t0.1":
            return OpError(code="rejected", reason="denied")
        if scene_id == "terminal-t0.2":
            await asyncio.Event().wait()
        return await clear(scene_id)

    async def scenario() -> None:
        for name in ("t0.1", "t0.2", "t0.3"):
            await windows.open(_session(name))
        monkeypatch.setattr(hub, "clear", mixed)
        monkeypatch.setattr("punt_lux.pty.terminal_keeper._SHUTDOWN_CLEAR_S", 0.1)
        await keeper._take_down_windows()

    asyncio.run(scenario())
    assert windows.shown == {"t0.1", "t0.2"}
    assert "denied" in caplog.text
    assert "1 unfinished" in caplog.text


def test_other_scenes_are_not_taken_for_terminal_windows() -> None:
    hub = StubHub()
    windows = TerminalWindows(hub.clients)

    async def scenario() -> None:
        from punt_lux.wire.operations import RenderRequest

        await hub.show(RenderRequest(scene_id="notes", elements=[]))
        await windows.refresh()

    asyncio.run(scenario())
    assert windows.shown == frozenset()


def test_a_foreign_terminal_scene_is_not_adopted() -> None:
    hub = StubHub()
    hub.add_foreign("terminal-x")
    windows = TerminalWindows(hub.clients)
    asyncio.run(windows.refresh())
    assert windows.shown == frozenset()


def test_a_foreign_terminal_scene_is_not_cleared() -> None:
    hub = StubHub()
    hub.add_foreign("terminal-x")
    windows = TerminalWindows(hub.clients)

    async def scenario() -> None:
        await windows.refresh()
        await windows.close("x")

    asyncio.run(scenario())
    assert hub.foreign == frozenset({"terminal-x"})


def test_a_foreign_scene_does_not_stop_the_same_session_opening() -> None:
    hub = StubHub()
    hub.add_foreign("terminal-t0.1")
    windows = TerminalWindows(hub.clients)

    async def scenario() -> None:
        await windows.refresh()
        await windows.open(_session("t0.1"))

    asyncio.run(scenario())
    assert sorted(hub.scenes) == ["terminal-t0.1"]


def test_a_session_id_with_a_newline_cannot_forge_a_failure_line() -> None:
    error = TerminalWindows._failure("shown", "t0.1\nWARNING forged", "no room")
    assert "\n" not in str(error)


def test_a_failure_list_is_one_bounded_line_whatever_the_hub_said() -> None:
    hub = StubHub()
    hub.refuse("no room\nWARNING forged\u202e" + "y" * 4000)
    windows = TerminalWindows(hub.clients)

    async def scenario() -> None:
        await windows.apply(SyncPlan(tuple(_session(f"t0.{n}") for n in range(8)), ()))

    with pytest.raises(WindowRefusedError) as refused:
        asyncio.run(scenario())
    text = str(refused.value)
    assert "\n" not in text
    assert "\u202e" not in text
    assert all(len(piece) <= 140 for piece in text.split("; "))


def test_every_failing_window_is_named_whatever_the_hub_said() -> None:
    hub = StubHub()
    hub.refuse("y" * 300)
    windows = TerminalWindows(hub.clients)

    async def scenario() -> None:
        await windows.apply(SyncPlan(tuple(_session(f"t0.{n}") for n in (1, 2, 3)), ()))

    with pytest.raises(WindowRefusedError) as refused:
        asyncio.run(scenario())
    for name in ("t0.1", "t0.2", "t0.3"):
        assert name in str(refused.value)


def test_a_long_list_of_failures_names_the_first_few_and_counts_the_rest() -> None:
    hub = StubHub()
    hub.refuse("no room")
    windows = TerminalWindows(hub.clients)

    async def scenario() -> None:
        await windows.apply(SyncPlan(tuple(_session(f"t0.{n}") for n in range(20)), ()))

    with pytest.raises(WindowRefusedError) as refused:
        asyncio.run(scenario())
    text = str(refused.value)
    assert text.count("not shown") == 5
    assert text.endswith("and 15 more")
    assert len(text) < 1000
