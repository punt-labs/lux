"""How often Files asks the Hub where its clients work."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Self, final

import pytest

from punt_lux.client.end_server import EndServer
from punt_lux.client.request_server import RequestHandler
from punt_lux.kernel.enabled_checkouts import EnabledCheckouts
from punt_lux.kernel.home_paths import LuxHome
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux_files import repository_discovery
from punt_lux_files.files_daemon import FilesDaemon
from punt_lux_files.files_hub import FilesHub
from punt_lux_files.repository_discovery import RepositoryDiscovery


@final
class _Hub:
    """Stand where the Hub is: count the questions and hold the connect signal."""

    _asked: int
    _connect: list[Callable[[], None]]
    __slots__ = ("_asked", "_connect")

    def __new__(cls, monkeypatch: pytest.MonkeyPatch) -> Self:
        self = super().__new__(cls)
        self._asked, self._connect = 0, []

        async def repositories(_: FilesHub) -> frozenset[str]:
            self._asked += 1
            return frozenset()

        async def scenes(_: FilesHub) -> frozenset[str]:
            return frozenset()

        def listener(
            _: FilesHub,
            _clicked: Callable[[str], None],
            _published: Callable[[str, object], None],
            connected: Callable[[], None],
            _requested: RequestHandler,
        ) -> SimpleNamespace:
            async def listen() -> None:
                self._connect.append(connected)
                connected()
                await asyncio.Event().wait()

            return SimpleNamespace(listen=listen)

        async def serve_open(_: FilesHub) -> None:
            return None

        monkeypatch.setattr(FilesHub, "serve_open", serve_open)
        monkeypatch.setattr(FilesHub, "repositories", repositories)
        monkeypatch.setattr(FilesHub, "scenes", scenes)
        monkeypatch.setattr(FilesHub, "listener", listener)
        return self

    @property
    def asked(self) -> int:
        return self._asked

    def connect_again(self) -> None:
        self._connect[0]()

    async def has_been_asked(self, times: int) -> None:
        async with asyncio.timeout(5):
            while self._asked < times:
                await asyncio.sleep(0.01)


@pytest.fixture
def hub(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> _Hub:
    monkeypatch.setenv("HOME", str(tmp_path))
    return _Hub(monkeypatch)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Return the time discovery reads, as its one settable element."""
    now = [1000.0]
    fake = SimpleNamespace(monotonic=lambda: now[0])
    monkeypatch.setattr(repository_discovery, "time", fake)
    return now


def discovery() -> RepositoryDiscovery:
    async def ended(_frame_id: str, _generation: FrameGeneration) -> None:
        """No frame is shown here, so none ends."""

    checkouts = EnabledCheckouts(LuxHome.resolve())
    return RepositoryDiscovery(FilesHub(EndServer(ended)), checkouts)


@pytest.mark.parametrize(("later", "questions"), [(29.0, 1), (30.0, 2)])
def test_the_hub_is_asked_again_only_after_the_interval(
    hub: _Hub, clock: list[float], later: float, questions: int
) -> None:
    looking = discovery()
    asyncio.run(looking.look())

    clock[0] += later
    asyncio.run(looking.look())

    assert hub.asked == questions


@pytest.mark.usefixtures("clock")
def test_look_again_makes_the_next_look_ask_at_once(hub: _Hub) -> None:
    looking = discovery()
    asyncio.run(looking.look())

    looking.look_again()
    asyncio.run(looking.look())

    assert hub.asked == 2


def test_files_asks_at_once_when_it_joins_a_hub_again(hub: _Hub) -> None:
    async def joined_twice() -> None:
        serving = asyncio.create_task(FilesDaemon(LuxHome.resolve()).serve())
        try:
            await hub.has_been_asked(1)
            hub.connect_again()
            await hub.has_been_asked(2)
        finally:
            serving.cancel()
            await asyncio.gather(serving, return_exceptions=True)

    asyncio.run(joined_twice())
