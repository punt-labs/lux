"""A replica pool wired to a real terminal link, pumped by hand instead of a thread."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Self
from unittest.mock import MagicMock

from punt_lux.display.connection.link_arrivals import (
    TerminalDown,
    TerminalFrames,
    TerminalUp,
)
from punt_lux.display.connection.outbox_applier import OutboxApplier
from punt_lux.display.connection.terminal_link import TerminalLink
from punt_lux.display.handoff import Handoff
from punt_lux.display.terminal.remote import RemoteSession
from punt_lux.display.terminal.remote_pool import RemotePool
from punt_lux.wire.stream.frames import Frame
from tests.display.connection.connection_harness import terminal_link_at


class TerminalRig:
    """What the render and connection threads do, one step at a time, in one thread.

    ``pump`` is one connection-thread pass followed by one frame's intake: it
    carries out what the pool posted, reads the daemon, and applies what arrived.
    """

    _handoff: Handoff
    _pool: RemotePool
    _link: TerminalLink
    _applier: OutboxApplier

    def __new__(cls, path: Path | None = None) -> Self:
        self = super().__new__(cls)
        self._handoff = Handoff.detached()
        self._pool = RemotePool(self._handoff)
        self._pool.wear("dark")
        if path is None:
            self._link = TerminalLink(self._handoff.inbox)
        else:
            self._link = terminal_link_at(self._handoff.inbox, path)
        self._applier = OutboxApplier(
            outbox=self._handoff.outbox,
            inbox=self._handoff.inbox,
            send=lambda _generation, _message, _now: None,
            offer=lambda _item, _now: (),
            terminal=self._link,
            screenshots=MagicMock(),
        )
        return self

    @property
    def pool(self) -> RemotePool:
        return self._pool

    def get(self, name: str) -> RemoteSession:
        return self._pool.get(name)

    def retain_only(self, names: set[str]) -> None:
        self._pool.retain_only(names)

    def pump(
        self, observe: Callable[[tuple[Frame, ...]], None] = lambda _: None
    ) -> bool:
        """Run one pass of both threads; return whether daemon frames arrived."""
        self._applier.apply(0.0)
        self._link.serve()
        arrived = False
        for arrival in self._handoff.drain():
            if not isinstance(arrival, TerminalUp | TerminalFrames | TerminalDown):
                raise AssertionError(arrival)
            self._pool.apply(arrival)
            if isinstance(arrival, TerminalFrames):
                observe(arrival.frames)
                arrived = True
        self._applier.apply(0.0)
        return arrived

    def close(self) -> None:
        self._pool.close()
        self._applier.apply(0.0)
        self._link.close()
