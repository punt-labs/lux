"""A worker-thread placement wakes the mesh loop before its periodic refresh."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from punt_lux.hub.mesh.dispatch import MeshDispatch
from punt_lux.hub.mesh.live_presence import LivePresence
from tests.hub.mesh.test_live_presence import BLUE, GOLD, LAYOUT, Desk
from tests.rest._fakes import DEFAULT_CONNECTION

if TYPE_CHECKING:
    import pytest


def test_notify_on_loop_and_detach_on_exit(monkeypatch: pytest.MonkeyPatch) -> None:
    desk = Desk()
    calls: list[str] = []
    original = MeshDispatch.changed

    async def run() -> None:
        loop = asyncio.get_running_loop()
        notified = asyncio.Event()

        async def delivered(count: int) -> None:
            await asyncio.wait_for(notified.wait(), 2)
            notified.clear()
            assert calls == [LAYOUT] * count

        def record(dispatch: MeshDispatch, layout: str) -> None:
            assert asyncio.get_running_loop() is loop
            calls.append(layout)
            original(dispatch, layout)
            notified.set()

        monkeypatch.setattr(MeshDispatch, "changed", record)
        with LivePresence(desk.rooms).running():
            await asyncio.to_thread(desk.move, BLUE)
            await delivered(1)
            await asyncio.to_thread(desk.move, GOLD)
            await delivered(2)
            await asyncio.to_thread(desk.factory.lifecycle.depart, DEFAULT_CONNECTION)
            await delivered(3)
            await asyncio.to_thread(desk.rooms.connected, "replacement")
            await delivered(4)
        await asyncio.to_thread(desk.rooms.disconnected, DEFAULT_CONNECTION)
        assert calls == [LAYOUT] * 4

        # A callback scheduled by an old runtime must not wake a stopped link.
        desk.dial = "replacement"
        with LivePresence(desk.rooms).running():
            desk.move(BLUE)
        await asyncio.sleep(0)
        assert calls == [LAYOUT] * 4

    asyncio.run(run())
    desk.rooms.disconnected(DEFAULT_CONNECTION)
