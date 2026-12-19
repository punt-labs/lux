"""Inbox: ordered, unbounded, waking the render loop on the empty edge."""

from __future__ import annotations

import logging
import threading
from typing import Self, cast

import pytest

from punt_lux.display.connection import (
    Arrival,
    ClientGeneration,
    Inbox,
    WakeGate,
)
from punt_lux.display.connection.arrivals import (
    ClientDeparted,
    ClientIdentified,
    ConnectionsFailed,
)
from punt_lux.display.connection.delivery_report import (
    DeliveryReport,
    InteractionOutcome,
)
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model.identity import HubId

_HUB = HubId("pembroke", 7)


class _Wakes:
    _count: list[None]
    __slots__ = ("_count",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._count = []
        return self

    @property
    def count(self) -> int:
        return len(self._count)

    def __call__(self) -> None:
        self._count.append(None)


def _inbox() -> tuple[Inbox, _Wakes]:
    wakes = _Wakes()
    gate = WakeGate()
    gate.open(wakes)
    return Inbox(gate), wakes


def _identified(n: int) -> ClientIdentified:
    return ClientIdentified(ClientGeneration(n), _HUB)


class TestInboxOrder:
    def test_drain_returns_arrivals_in_posting_order(self) -> None:
        inbox, _ = _inbox()
        posted = [_identified(n) for n in range(5)]
        for arrival in posted:
            inbox.post(arrival)
        assert inbox.drain() == tuple(posted)

    def test_drain_empties_the_inbox(self) -> None:
        inbox, _ = _inbox()
        inbox.post(_identified(1))
        inbox.drain()
        assert inbox.drain() == ()

    def test_order_holds_across_kinds(self) -> None:
        inbox, _ = _inbox()
        a = _identified(1)
        b = ClientDeparted(ClientGeneration(1), _HUB)
        c = ConnectionsFailed(ProgrammerError("x"))
        for arrival in (a, b, c):
            inbox.post(arrival)
        assert inbox.drain() == (a, b, c)


class TestInboxWake:
    def test_the_first_arrival_wakes(self) -> None:
        inbox, wakes = _inbox()
        inbox.post(_identified(1))
        assert wakes.count == 1

    def test_later_arrivals_do_not_wake_again(self) -> None:
        inbox, wakes = _inbox()
        for n in range(10):
            inbox.post(_identified(n))
        assert wakes.count == 1

    def test_draining_rearms_the_wake(self) -> None:
        inbox, wakes = _inbox()
        inbox.post(_identified(1))
        inbox.drain()
        inbox.post(_identified(2))
        assert wakes.count == 2

    def test_a_closed_gate_swallows_the_wake_but_keeps_the_arrival(self) -> None:
        inbox = Inbox(WakeGate())
        inbox.post(_identified(1))
        assert inbox.drain() == (_identified(1),)


class TestInboxBounds:
    def test_it_is_unbounded(self) -> None:
        inbox, _ = _inbox()
        for n in range(5000):
            inbox.post(_identified(n))
        assert len(inbox.drain()) == 5000

    def test_the_peak_is_tracked(self) -> None:
        inbox, _ = _inbox()
        for n in range(7):
            inbox.post(_identified(n))
        inbox.drain()
        inbox.post(_identified(9))
        assert inbox.peak == 7

    def test_the_peak_is_logged_when_it_doubles_past_the_floor(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        inbox, _ = _inbox()
        with caplog.at_level(logging.INFO):
            for n in range(300):
                inbox.post(_identified(n))
        sizes = [r.getMessage() for r in caplog.records]
        assert sizes == [
            "the render inbox reached 64 arrivals",
            "the render inbox reached 128 arrivals",
            "the render inbox reached 256 arrivals",
        ]

    def test_a_small_inbox_logs_nothing(self, caplog: pytest.LogCaptureFixture) -> None:
        inbox, _ = _inbox()
        with caplog.at_level(logging.INFO):
            for n in range(10):
                inbox.post(_identified(n))
        assert caplog.records == []


class TestInboxTyping:
    def test_a_value_outside_the_union_is_a_defect(self) -> None:
        inbox, _ = _inbox()
        with pytest.raises(ProgrammerError, match="takes arrivals"):
            inbox.post(cast("Arrival", object()))

    def test_a_refused_value_leaves_the_inbox_empty(self) -> None:
        inbox, _ = _inbox()
        with pytest.raises(ProgrammerError):
            inbox.post(cast("Arrival", "not an arrival"))
        assert inbox.drain() == ()


class TestInboxThreads:
    def test_a_producer_thread_and_a_draining_thread_lose_nothing(self) -> None:
        inbox, wakes = _inbox()
        total = 20000
        received: list[Arrival] = []
        done = threading.Event()

        def produce() -> None:
            for n in range(total):
                inbox.post(_identified(n))
            done.set()

        thread = threading.Thread(target=produce)
        thread.start()
        while not done.is_set() or len(received) < total:
            received.extend(inbox.drain())
        thread.join()
        assert received == [_identified(n) for n in range(total)]
        assert wakes.count >= 1


def test_a_delivery_report_is_an_arrival() -> None:
    inbox = Inbox(WakeGate())
    report = DeliveryReport((InteractionOutcome(3, "deferred"),))
    inbox.post(report)
    assert inbox.drain() == (report,)
