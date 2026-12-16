"""CommitGate — the per-mode answer to "does this frame or blur fire a commit?"."""

from __future__ import annotations

from typing import Self

from punt_lux.display.renderers.imgui.commit_gate import (
    _GATES,
    LiveCommitGate,
    OnCommitGate,
    gate_for,
)
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.wire.model.elements.input_behavior import COMMIT_MODES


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
        gate = OnCommitGate(WidgetState(TableStates()), "it")
        assert not gate.fires_while_active(edited=True)

    def test_always_flushes_on_blur(self) -> None:
        assert OnCommitGate(WidgetState(TableStates()), "it").flushes_on_blur(
            edited=False, cancelled=False
        )

    def test_sent_is_a_no_op(self) -> None:
        gate = OnCommitGate(WidgetState(TableStates()), "it")
        gate.sent()
        assert gate.flushes_on_blur(edited=False, cancelled=False)


class TestLiveCommitGate:
    def test_fires_only_after_the_pause(self) -> None:
        clock = _Clock()
        gate = LiveCommitGate(WidgetState(TableStates()), "it", clock)
        assert not gate.fires_while_active(edited=True)
        clock.advance(0.2)
        assert gate.fires_while_active(edited=False)

    def test_does_not_fire_without_an_edit(self) -> None:
        clock = _Clock()
        gate = LiveCommitGate(WidgetState(TableStates()), "it", clock)
        clock.advance(5)
        assert not gate.fires_while_active(edited=False)

    def test_sent_cleans_the_buffer_so_blur_does_not_repeat(self) -> None:
        clock = _Clock()
        gate = LiveCommitGate(WidgetState(TableStates()), "it", clock)
        gate.fires_while_active(edited=True)
        assert gate.flushes_on_blur(edited=False, cancelled=False)
        gate.sent()
        assert not gate.flushes_on_blur(edited=False, cancelled=False)

    def test_this_frames_edit_is_flushed_even_when_nothing_is_pending(self) -> None:
        # A keystroke and Enter in one frame never reach fires_while_active.
        gate = LiveCommitGate(WidgetState(TableStates()), "it", _Clock())
        assert gate.flushes_on_blur(edited=True, cancelled=False)

    def test_escape_cancels_a_pending_edit(self) -> None:
        gate = LiveCommitGate(WidgetState(TableStates()), "it", _Clock())
        gate.fires_while_active(edited=True)
        assert not gate.flushes_on_blur(edited=True, cancelled=True)
        assert not gate.flushes_on_blur(edited=False, cancelled=False)  # cleared


class TestGateFor:
    def test_every_commit_mode_has_a_gate(self) -> None:
        for mode in COMMIT_MODES:
            assert gate_for(mode, WidgetState(TableStates()), "it") is not None

    def test_the_gate_table_covers_exactly_the_commit_modes(self) -> None:
        assert set(_GATES) == set(COMMIT_MODES)

    def test_live_mode_selects_the_live_gate(self) -> None:
        assert isinstance(
            gate_for("live", WidgetState(TableStates()), "it"), LiveCommitGate
        )

    def test_escape_does_not_change_an_on_commit_gate(self) -> None:
        # The reverted text it commits is the value the edit started from.
        gate = gate_for("on_commit", WidgetState(TableStates()), "it")
        assert gate.flushes_on_blur(edited=True, cancelled=True)

    def test_on_commit_mode_selects_the_on_commit_gate(self) -> None:
        assert isinstance(
            gate_for("on_commit", WidgetState(TableStates()), "it"), OnCommitGate
        )


class TestModeSwitchOnTheSameElement:
    def test_live_to_on_commit_to_live_does_not_refire_the_old_edit(self) -> None:
        state, clock = WidgetState(TableStates()), _Clock()
        live = gate_for("live", state, "it", clock)
        live.fires_while_active(edited=True)  # a dirty live edit
        # The scene is replaced with the same id in on_commit mode; it blurs.
        on_commit = gate_for("on_commit", state, "it", clock)
        assert on_commit.flushes_on_blur(edited=False, cancelled=False)
        on_commit.sent()
        # Back to live, refocused with no new keystroke, long after the old edit.
        clock.advance(5)
        again = gate_for("live", state, "it", clock)
        assert not again.fires_while_active(edited=False)

    def test_a_same_mode_repush_keeps_the_live_edit_pending(self) -> None:
        state, clock = WidgetState(TableStates()), _Clock()
        gate_for("live", state, "it", clock).fires_while_active(edited=True)
        clock.advance(0.2)
        assert gate_for("live", state, "it", clock).fires_while_active(edited=False)
