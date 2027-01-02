"""Match the daemon's session announcement to the reply for that exact click."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from contextlib import contextmanager
from typing import TYPE_CHECKING, Self, final

from punt_lux.client.window_launch import WindowLaunch

if TYPE_CHECKING:
    from collections.abc import Generator, Iterable


@final
class SessionLaunches:
    """Join the menu and watcher on one helper event loop, independent of order."""

    _waiting: set[asyncio.Event]
    _sessions: OrderedDict[str, WindowLaunch]
    _attempts: dict[str, str]
    _unconfirmed: set[str]
    __slots__ = ("_attempts", "_sessions", "_unconfirmed", "_waiting")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._waiting = set()
        self._sessions = OrderedDict()
        self._attempts = {}
        self._unconfirmed = set()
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

    def needs_refresh(self, session: str) -> bool:
        """Check whether installation may have succeeded without a reply."""
        return session in self._unconfirmed

    async def attempt(self, session: str) -> WindowLaunch:
        """Claim the callback once and keep its proof tied to this session.

        Only the Hub can spend the proof. If a late install races a retry after
        readback, the same single-use proof cannot install a second window.
        """
        if session not in self._attempts:
            launch = await self.take(session)
            if not launch:
                return launch
            self._attempts[session] = launch.headers({})["X-Lux-Launch"]
        self._unconfirmed.add(session)
        return WindowLaunch(self._attempts[session])

    def finished(self, session: str) -> None:
        """No click accompanies a rename, a later restoration or an ended shell."""
        self._attempts.pop(session, None)
        self._unconfirmed.discard(session)

    def observed(self, shown: Iterable[str]) -> None:
        """Settle uncertain installs only after reading our windows from the Hub."""
        for session in shown:
            self.finished(session)
        self._unconfirmed.clear()

    def retain(self, missing: Iterable[str]) -> None:
        """Discard failed attempts for sessions gone during a watch outage."""
        for session in self._attempts.keys() - set(missing):
            self.finished(session)
