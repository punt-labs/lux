"""Outbox: render-to-connection values, each post poking the connection loop."""

from __future__ import annotations

from typing import Self, cast

import pytest

from punt_lux.display.connection import ClientGeneration, Outbound, Outbox
from punt_lux.display.connection.outbound import Reply, Stop
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model import PongMessage


class _Pokes:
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


class TestOutbox:
    def test_drain_returns_values_in_posting_order(self) -> None:
        outbox = Outbox(_Pokes())
        values = [Reply(ClientGeneration(n), PongMessage()) for n in range(4)]
        for value in values:
            outbox.post(value)
        assert outbox.drain() == tuple(values)

    def test_every_post_pokes_the_loop(self) -> None:
        pokes = _Pokes()
        outbox = Outbox(pokes)
        outbox.post(Stop())
        outbox.post(Stop())
        assert pokes.count == 2

    def test_drain_empties_it(self) -> None:
        outbox = Outbox(_Pokes())
        outbox.post(Stop())
        outbox.drain()
        assert outbox.drain() == ()

    def test_a_value_outside_the_union_is_a_defect(self) -> None:
        outbox = Outbox(_Pokes())
        with pytest.raises(ProgrammerError, match="takes outbound values"):
            outbox.post(cast("Outbound", object()))

    def test_a_refused_value_is_not_queued_or_poked(self) -> None:
        pokes = _Pokes()
        outbox = Outbox(pokes)
        with pytest.raises(ProgrammerError):
            outbox.post(cast("Outbound", 3))
        assert (outbox.drain(), pokes.count) == ((), 0)
