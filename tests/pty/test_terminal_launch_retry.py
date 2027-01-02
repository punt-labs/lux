"""A failed terminal show must never turn into an unrelated maintenance show."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from punt_lux.client.window_launch import WindowLaunch
from punt_lux.pty.daemon_exchange import DaemonExchange
from punt_lux.pty.listed_session import ListedSession
from punt_lux.pty.session_watch import SessionWatch
from punt_lux.pty.terminal_keeper import TerminalKeeper
from punt_lux.pty.terminal_windows import TerminalWindows, WindowRefusedError
from punt_lux.wire.operations import OpError, RenderRequest, SceneShown
from tests.pty.stub_hub import StubHub


@pytest.mark.parametrize("failure", ["offline", "refused", "lost reply", "expired"])
def test_keeper_reconciles_the_clicked_window(
    monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    hub = StubHub()
    windows = TerminalWindows(hub.clients)
    keeper = TerminalKeeper(DaemonExchange(Path("unused")), windows)
    watch = MagicMock(spec=SessionWatch)
    watch.listing.return_value = SimpleNamespace(live={"t0.1": "shell"})
    watch.drain.return_value = []

    def reconnect(_timeout: float) -> list[object]:
        keeper.resync()
        return []

    watch.events.side_effect = reconnect
    monkeypatch.setattr(SessionWatch, "open", MagicMock(return_value=watch))
    with WindowLaunch("clicked").serving(), hub.launches.starting():
        hub.launches.started("t0.1")
    attempts: list[str] = []
    install = hub.show

    async def show(request: RenderRequest) -> SceneShown | OpError:
        key = WindowLaunch.current().headers({}).get("X-Lux-Launch", "")
        attempts.append(key)
        if key and failure == "expired":
            return OpError(code="rejected", reason="expired")
        if len(attempts) == 1:
            if failure == "refused":
                return OpError(code="rejected", reason="busy")
            if failure == "lost reply":
                await install(request)
            raise OSError("disconnected")
        return await install(request)

    monkeypatch.setattr(hub, "show", show)

    async def exercise() -> None:
        with pytest.raises(WindowRefusedError):
            await keeper._watch()
        hub.go_down()
        with pytest.raises(WindowRefusedError, match="unreadable"):
            await keeper._watch()
        assert attempts == ["clicked"]
        hub.come_up()
        if failure == "expired":
            with pytest.raises(WindowRefusedError, match="expired"):
                await keeper._watch()
            assert not hub.scenes
            return
        await keeper._watch()
        assert hub.shows == ["terminal-t0.1"]
        assert attempts == ["clicked"] * (1 if failure == "lost reply" else 2)
        await windows.open(ListedSession("t0.1", "renamed", "running"))
        assert attempts[-1] == ""

    asyncio.run(exercise())
