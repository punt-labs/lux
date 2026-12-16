"""LogFollow — whether a log view is pinned to its newest line."""

from __future__ import annotations

from punt_lux.display.renderers.imgui.log_follow import LogFollow
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState


def test_a_view_at_the_bottom_is_pinned() -> None:
    assert LogFollow(WidgetState(TableStates()), "log").is_pinned(500.0, 500.0) is True


def test_a_fresh_view_is_pinned() -> None:
    assert LogFollow(WidgetState(TableStates()), "log").is_pinned(0.0, 0.0) is True


def test_a_view_scrolled_up_is_not_pinned() -> None:
    assert LogFollow(WidgetState(TableStates()), "log").is_pinned(100.0, 500.0) is False


def test_pinned_state_is_observable() -> None:
    state = WidgetState(TableStates())
    LogFollow(state, "log").is_pinned(100.0, 500.0)
    assert state.observable_snapshot() == {"log:log_stick": False}
