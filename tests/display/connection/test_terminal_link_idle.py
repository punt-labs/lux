"""With no terminal waiting, the link holds its Hub's stream quietly."""

from __future__ import annotations

import socket
from collections.abc import Iterator
from typing import Self
from unittest.mock import patch

import pytest

from punt_lux.display.connection.link_arrivals import (
    TerminalArrival,
    TerminalDown,
    TerminalUp,
)
from punt_lux.display.connection.terminal_link import TerminalLink


class _Clock:
    """A settable monotonic clock."""

    _now: float

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._now = 100.0
        return self

    def __call__(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


class _Hub:
    """A link and the far ends of the streams its Hub opened on it."""

    link: TerminalLink
    posted: list[TerminalArrival]
    _ends: list[socket.socket]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.posted, self._ends = [], []
        self.link = TerminalLink("okinos", self.posted.append)
        return self

    def dial(self) -> socket.socket:
        ours, theirs = socket.socketpair()
        self._ends.append(theirs)
        self.link.offer(ours)
        return theirs

    def close(self) -> None:
        self.link.close()
        for end in self._ends:
            end.close()


@pytest.fixture
def clock() -> Iterator[_Clock]:
    clock = _Clock()
    with patch("punt_lux.display.connection.redial_policy.time.monotonic", clock):
        yield clock


@pytest.fixture
def hub() -> Iterator[_Hub]:
    hub = _Hub()
    yield hub
    hub.close()


def _lose_streams(hub: _Hub, clock: _Clock, count: int) -> list[float]:
    """Close ``count`` streams and return how long each put off the next."""
    delays: list[float] = []
    for _ in range(count):
        far = hub.dial()
        hub.link.serve()
        far.close()
        hub.link.serve()
        delays.append(hub.link._redial.seconds_until_due())
        clock.advance(delays[-1])
    return delays


def test_an_idle_link_with_no_stream_posts_nothing_and_sleeps(hub: _Hub) -> None:
    hub.link.wanted(1, has_replicas=False)
    hub.link.serve()
    assert (hub.posted, hub.link.seconds_until_service()) == ([], float("inf"))


@pytest.mark.usefixtures("clock")
def test_an_idle_link_takes_an_offered_stream_at_once(hub: _Hub) -> None:
    hub.link.wanted(1, has_replicas=False)
    hub.dial()
    hub.link.serve()
    assert hub.posted == [TerminalUp(1)]


def test_lost_idle_streams_back_off_to_thirty_seconds(hub: _Hub, clock: _Clock) -> None:
    hub.link.wanted(1, has_replicas=False)
    assert _lose_streams(hub, clock, 7) == [1, 2, 4, 8, 16, 30, 30]


def test_a_waiting_terminals_stream_is_retried_every_second(
    hub: _Hub, clock: _Clock
) -> None:
    hub.link.wanted(1)
    assert _lose_streams(hub, clock, 4) == [1, 1, 1, 1]


def test_a_terminal_opened_during_the_backoff_takes_the_stream_at_once(
    hub: _Hub, clock: _Clock
) -> None:
    hub.link.wanted(1, has_replicas=False)
    _lose_streams(hub, clock, 6)
    clock.advance(-29.0)  # deep inside the 30 s wait
    hub.dial()
    hub.posted.clear()
    hub.link.serve()
    assert hub.posted == []
    hub.link.wanted(2)
    hub.link.serve()
    assert hub.posted == [TerminalUp(2)]


@pytest.mark.usefixtures("clock")
def test_losing_an_open_idle_stream_is_posted_once(hub: _Hub) -> None:
    hub.link.wanted(1, has_replicas=False)
    far = hub.dial()
    hub.link.serve()
    far.close()
    hub.link.serve()
    hub.link.serve()
    assert [type(a) for a in hub.posted] == [TerminalUp, TerminalDown]
