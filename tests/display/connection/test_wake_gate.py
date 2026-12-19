"""WakeGate: closed until the render thread supplies GLFW's wake."""

from __future__ import annotations

from typing import Self

from punt_lux.display.connection import WakeGate


class _CountingWake:
    _calls: list[None]
    __slots__ = ("_calls",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._calls = []
        return self

    @property
    def calls(self) -> int:
        return len(self._calls)

    def __call__(self) -> None:
        self._calls.append(None)


class TestWakeGate:
    def test_it_starts_closed(self) -> None:
        assert not WakeGate().is_open

    def test_waking_a_closed_gate_does_nothing_and_raises_nothing(self) -> None:
        WakeGate().wake()

    def test_an_open_gate_calls_the_wake(self) -> None:
        gate, wake = WakeGate(), _CountingWake()
        gate.open(wake)
        gate.wake()
        assert wake.calls == 1

    def test_a_wake_before_opening_is_not_replayed(self) -> None:
        gate, wake = WakeGate(), _CountingWake()
        gate.wake()
        gate.open(wake)
        assert wake.calls == 0

    def test_closing_stops_the_wake(self) -> None:
        gate, wake = WakeGate(), _CountingWake()
        gate.open(wake)
        gate.close()
        gate.wake()
        assert wake.calls == 0

    def test_the_wake_is_visible_whenever_the_gate_reads_open(self) -> None:
        seen: list[bool] = []

        def wake() -> None:
            seen.append(gate.is_open)

        gate = WakeGate()
        gate.open(wake)
        gate.wake()
        assert seen == [True]
