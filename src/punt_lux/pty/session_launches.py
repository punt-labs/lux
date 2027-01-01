"""Match the daemon's session announcement to the reply for that exact click."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from contextlib import contextmanager
from typing import TYPE_CHECKING, Self, final

from punt_lux.client.window_launch import WindowLaunch

if TYPE_CHECKING:
    from collections.abc import Generator


@final
class SessionLaunches:
    """Join the menu and watcher on one helper event loop, independent of order."""

    _waiting: set[asyncio.Event]
    _sessions: OrderedDict[str, WindowLaunch]
    __slots__ = ("_sessions", "_waiting")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._waiting = set()
        self._sessions = OrderedDict()
        return self

    @contextmanager
    def starting(self) -> Generator[None]:
        """Hold early window announcements until the daemon names the session."""
        done = asyncio.Event()
        self._waiting.add(done)
        try:
            yield
        finally:
            self._waiting.remove(done)
            done.set()

    def started(self, session: str) -> None:
        """Remember a late announcement by session, never by arrival order."""
        self._sessions[session] = WindowLaunch.current()
        if len(self._sessions) > 1024:
            self._sessions.popitem(last=False)

    async def take(self, session: str) -> WindowLaunch:
        """Match this announcement only against requests already in flight."""
        for done in tuple(self._waiting):
            await done.wait()
        return self._sessions.pop(session, WindowLaunch())
