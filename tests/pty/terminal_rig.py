"""A replica pool wired to a real terminal link, pumped by hand instead of a thread."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from socket import socket
from typing import Self
from unittest.mock import MagicMock

from punt_lux.display.connection.link_arrivals import (
    HubTerminalArrival,
    TerminalDeparted,
    TerminalFrames,
    TerminalOffered,
)
from punt_lux.display.connection.outbox_applier import OutboxApplier
from punt_lux.display.connection.terminal_links import TerminalLinks
from punt_lux.display.handoff import Handoff
from punt_lux.display.terminal.input_pauses import InputPauses
from punt_lux.display.terminal.remote import RemoteSession
from punt_lux.display.terminal.remote_pool import RemotePool
from punt_lux.wire.stream.frames import Frame
from tests.display.connection.connection_harness import HUB, offer_daemon
from tests.pty.running_display import RunningDisplay
from tests.pty.tunnel_display import TunnelDisplay


class TerminalRig:
    """What the render and connection threads do, one step at a time, in one thread.

    ``pump`` is one connection-thread pass followed by one frame's intake: it
    carries out what the pool posted, reads the daemon, and applies what arrived.
    It takes a new connection whenever it holds none: from a Hub's tunnel through
    a ``TunnelDisplay``, or straight to a daemon path. ``restarted`` is a
    Display starting now, which holds the terminals it finds running.
    """

    _handoff: Handoff
    _pool: RemotePool
    _links: TerminalLinks
    _applier: OutboxApplier
    _source: Path | TunnelDisplay | None
    _offered: socket | None

    def __new__(
        cls,
        source: Path | TunnelDisplay | None = None,
        *,
        restarted: bool = False,
    ) -> Self:
        self = super().__new__(cls)
        self._handoff = Handoff.detached()
        pauses = InputPauses() if restarted else RunningDisplay.pauses()
        self._pool = RemotePool(self._handoff, HUB, pauses=pauses.for_hub(HUB))
        self._pool.wear("dark")
        self._source, self._offered = source, None
        self._links = TerminalLinks(self._handoff.inbox, lambda _hub: True)
        self._applier = OutboxApplier(
            outbox=self._handoff.outbox,
            inbox=self._handoff.inbox,
            send=lambda _generation, _message, _now: None,
            offer=lambda _item, _now: (),
            terminal=self._links,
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
        if self._is_stream_gone():
            self._offer()
        self._links.serve()
        arrived = False
        for arrival in self._handoff.drain():
            if not isinstance(arrival, HubTerminalArrival):
                raise AssertionError(arrival)
            report = arrival.arrival
            if isinstance(report, TerminalFrames):
                observe(report.frames)
                arrived = True
            if not isinstance(report, TerminalOffered | TerminalDeparted):
                self._pool.apply(report)
        self._applier.apply(0.0)
        return arrived

    def _is_stream_gone(self) -> bool:
        return self._offered is None or self._offered.fileno() == -1

    def _offer(self) -> None:
        match self._source:
            case Path():
                with suppress(OSError):
                    self._offered = offer_daemon(self._links, self._source)
            case TunnelDisplay():
                if (stream := self._source.poll()) is not None:
                    self._offered = stream
                    self._links.offer(HUB, stream)
            case None:
                pass

    def close(self) -> None:
        self._pool.close()
        self._applier.apply(0.0)
        self._links.close()
