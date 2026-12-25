"""A list change that arrives while the keeper reconnects is not dropped."""

from __future__ import annotations

import asyncio
import contextlib
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.terminal_keeper import TerminalKeeper
from punt_lux.wire.stream.session_events import LaunchersChanged


def test_a_change_drained_at_connect_asks_for_the_list_again() -> None:
    watch = MagicMock()
    watch.listing.return_value.running = {}
    watch.drain.return_value = [LaunchersChanged()]
    watch.events.return_value = []
    windows = MagicMock(refresh=AsyncMock(), apply=AsyncMock(), clear=AsyncMock())
    windows.shown = frozenset()
    asked = MagicMock()
    keeper = TerminalKeeper(MagicMock(), windows, asked)

    async def one_connect() -> None:
        task = asyncio.create_task(keeper.serve())
        async with asyncio.timeout(5):
            while not watch.events.called:
                await asyncio.sleep(0.01)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    with patch("punt_lux.pty.terminal_keeper.SessionWatch.open", return_value=watch):
        asyncio.run(one_connect())

    assert asked.call_count == 2  # once at connect, once for the drained change
