"""CommitGate — the per-mode answer to "does this frame or blur fire a commit?"."""

from __future__ import annotations

from typing import Self

from punt_lux.display.renderers.imgui.commit_gate import (
    LiveCommitGate,
    OnCommitGate,
    gate_for,
)
from punt_lux.display.replica.widget_state import WidgetState


class _Clock:
    _now: float

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._now = 10.0
        return self

    def __call__(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


class TestOnCommitGate:
    def test_never_fires_while_active(self) -> None:
        gate = OnCommitGate()
        assert not gate.fires_while_active(edited=True)

    def test_always_flushes_on_blur(self) -> None:
        assert OnCommitGate().flushes_on_blur()

    def test_sent_is_a_no_op(self) -> None:
        gate = OnCommitGate()
        gate.sent()
        assert gate.flushes_on_blur()


class TestLiveCommitGate:
    def test_fires_only_after_the_pause(self) -> None:
        clock = _Clock()
        gate = LiveCommitGate(WidgetState(), "it", clock)
        assert not gate.fires_while_active(edited=True)
        clock.advance(0.2)
        assert gate.fires_while_active(edited=False)

    def test_does_not_fire_without_an_edit(self) -> None:
        clock = _Clock()
        gate = LiveCommitGate(WidgetState(), "it", clock)
        clock.advance(5)
        assert not gate.fires_while_active(edited=False)

    def test_sent_cleans_the_buffer_so_blur_does_not_repeat(self) -> None:
        clock = _Clock()
        gate = LiveCommitGate(WidgetState(), "it", clock)
        gate.fires_while_active(edited=True)
        assert gate.flushes_on_blur()
        gate.sent()
        assert not gate.flushes_on_blur()


class TestGateFor:
    def test_live_mode_selects_the_live_gate(self) -> None:
        assert isinstance(gate_for("live", WidgetState(), "it"), LiveCommitGate)

    def test_on_commit_mode_selects_the_on_commit_gate(self) -> None:
        assert isinstance(gate_for("on_commit", WidgetState(), "it"), OnCommitGate)
