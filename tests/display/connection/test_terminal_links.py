"""TerminalLinks keeps a Hub's link only while the Hub or a terminal needs it."""

from __future__ import annotations

import socket
import time
from collections.abc import Iterator
from typing import Self
from unittest.mock import MagicMock

import pytest

pytest.importorskip("imgui_bundle")

from punt_lux.display.connection.link_arrivals import HubTerminalArrival
from punt_lux.display.connection.outbox_applier import OutboxApplier
from punt_lux.display.connection.terminal_links import TerminalLinks
from punt_lux.display.handoff import Handoff
from punt_lux.display.terminal.remote_pools import RemotePools
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

_HUB = HubId("okinos", 1)


class _Display:
    """Both threads' terminal halves, stepped by hand, with Hubs on socket pairs."""

    handoff: Handoff
    pools: RemotePools
    links: TerminalLinks
    present: set[HubId]
    _applier: OutboxApplier
    _ends: dict[HubId, socket.socket]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.handoff = Handoff.detached()
        self.pools = RemotePools(self.handoff)
        self.pools.wear("dark")
        self.present = set()
        self.links = TerminalLinks(self.handoff.inbox, self.present.__contains__)
        self._applier = OutboxApplier(
            outbox=self.handoff.outbox,
            inbox=self.handoff.inbox,
            send=lambda _generation, _message, _now: None,
            offer=lambda _item, _now: (),
            terminal=self.links,
            screenshots=MagicMock(),
        )
        self._ends = {}
        return self

    def start(self, hub: HubId) -> None:
        """Connect ``hub`` and have it offer a terminal stream."""
        self.present.add(hub)
        self.offer(hub)

    def offer(self, hub: HubId) -> None:
        theirs, ours = socket.socketpair()
        if (held := self._ends.pop(hub, None)) is not None:
            held.close()
        self._ends[hub] = theirs
        self.links.offer(hub, ours)

    def stop(self, hub: HubId) -> None:
        self.present.discard(hub)
        self.drop_stream(hub)

    def drop_stream(self, hub: HubId) -> None:
        self._ends.pop(hub).close()

    def settle(self) -> None:
        """Run both threads until neither has anything left to say to the other."""
        for _ in range(5):
            self._applier.apply(0.0)
            self.links.serve()
            for arrival in self.handoff.drain():
                assert isinstance(arrival, HubTerminalArrival)
                self.pools.apply(arrival)

    def held(self) -> tuple[set[HubId], set[HubId]]:
        return set(self.links._links), set(self.pools._pools)

    def close(self) -> None:
        self.pools.close()
        self._applier.apply(0.0)
        self.links.close()
        for end in self._ends.values():
            end.close()


@pytest.fixture
def display() -> Iterator[_Display]:
    display = _Display()
    yield display
    display.close()


def test_a_hundred_hub_restarts_leave_nothing_behind(display: _Display) -> None:
    for pid in range(1, 101):
        hub = HubId("okinos", pid)
        display.start(hub)
        terminal = HubScopedKey(hub, "ta1")
        display.pools.get(terminal)
        display.settle()
        display.stop(hub)
        display.settle()
        display.pools.retain_only(())
        display.settle()

    assert display.held() == (set(), set())


def test_a_departed_hub_with_no_terminals_is_forgotten(display: _Display) -> None:
    display.start(_HUB)
    display.settle()
    display.stop(_HUB)
    display.settle()

    assert display.held() == (set(), set())


def test_the_hubs_content_leaving_after_its_stream_is_enough(
    display: _Display,
) -> None:
    display.start(_HUB)
    display.settle()
    display.drop_stream(_HUB)
    display.settle()
    display.present.discard(_HUB)
    display.settle()

    assert display.held() == (set(), set())


def test_a_connected_hub_keeps_its_link_between_streams(display: _Display) -> None:
    display.start(_HUB)
    display.settle()
    display.drop_stream(_HUB)
    display.settle()

    assert display.held() == ({_HUB}, {_HUB})


def test_a_hub_holding_its_stream_keeps_its_link(display: _Display) -> None:
    display.start(_HUB)
    display.settle()
    display.present.discard(_HUB)
    display.settle()

    assert display.held() == ({_HUB}, {_HUB})


def test_a_shown_terminal_keeps_its_departed_hub_until_it_goes(
    display: _Display,
) -> None:
    display.start(_HUB)
    session = display.pools.get(HubScopedKey(_HUB, "ta1"))
    display.settle()
    display.stop(_HUB)
    display.settle()

    assert display.held() == ({_HUB}, {_HUB})
    assert "okinos" in session.status

    display.pools.retain_only(())
    display.settle()

    assert display.held() == (set(), set())


def test_a_hub_that_returns_after_being_forgotten_is_served_again(
    display: _Display,
) -> None:
    display.start(_HUB)
    display.settle()
    display.stop(_HUB)
    display.settle()

    display.start(_HUB)
    display.pools.get(HubScopedKey(_HUB, "ta1"))
    display.settle()

    assert display.links._links[_HUB].is_connected


def test_a_stream_offered_as_the_hub_is_retired_is_replaced(display: _Display) -> None:
    """The retiring pool's release may close a newer stream; the Hub offers again."""
    display.start(_HUB)
    display.settle()
    display.stop(_HUB)
    display.links.serve()  # the departure is on its way to the render thread
    display.start(_HUB)
    display.settle()
    deadline = time.monotonic() + 5  # past the backoff the lost stream earned
    while not display.links._links[_HUB].is_connected:
        assert time.monotonic() < deadline, "the Hub's terminal never came back"
        if not display.links._links[_HUB].holds_stream:
            display.offer(_HUB)
        display.settle()
        time.sleep(0.02)
