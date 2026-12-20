"""LiveCommitDebounce — the live input's debounce timer and dirty flag.

Models ``Tick`` / ``LiveCommit`` / the ``quiet`` counter of
``docs/specs/commit_on_idle_reconciliation.tex``: a commit is due only after the
interval has elapsed since the last edit, and only while the buffer is dirty.
"""

from __future__ import annotations

from typing import Self

from punt_lux.display.renderers.imgui.live_commit_debounce import LiveCommitDebounce
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState


class _Clock:
    _now: float

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._now = 100.0
        return self

    def __call__(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


def _debounce(state: WidgetState, clock: _Clock) -> LiveCommitDebounce:
    return LiveCommitDebounce(state, "it", clock=clock, interval=0.15)


class TestLiveCommitDebounce:
    def test_a_clean_buffer_is_never_due(self) -> None:
        clock = _Clock()
        clock.advance(10)
        assert not _debounce(WidgetState(TableStates()), clock).is_due()

    def test_an_edit_is_not_due_immediately(self) -> None:
        clock = _Clock()
        deb = _debounce(WidgetState(TableStates()), clock)
        deb.touch()
        assert deb.is_pending()
        assert not deb.is_due()

    def test_an_edit_is_due_after_the_interval(self) -> None:
        clock = _Clock()
        deb = _debounce(WidgetState(TableStates()), clock)
        deb.touch()
        clock.advance(0.15)
        assert deb.is_due()

    def test_a_further_edit_restarts_the_interval(self) -> None:
        clock = _Clock()
        deb = _debounce(WidgetState(TableStates()), clock)
        deb.touch()
        clock.advance(0.10)
        deb.touch()
        clock.advance(0.10)
        assert not deb.is_due()

    def test_clear_makes_the_buffer_clean(self) -> None:
        clock = _Clock()
        deb = _debounce(WidgetState(TableStates()), clock)
        deb.touch()
        deb.clear()
        clock.advance(1)
        assert not deb.is_pending()
        assert not deb.is_due()

    def test_state_is_id_scoped_and_survives_a_new_instance(self) -> None:
        clock = _Clock()
        state = WidgetState(TableStates())
        _debounce(state, clock).touch()
        assert _debounce(state, clock).is_pending()
        assert not LiveCommitDebounce(state, "other", clock=clock).is_pending()

    def test_discard_for_clears_the_pending_edit(self) -> None:
        clock = _Clock()
        state = WidgetState(TableStates())
        _debounce(state, clock).touch()
        state.discard_for("it")
        assert not _debounce(state, clock).is_pending()
