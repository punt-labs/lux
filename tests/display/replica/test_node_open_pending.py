"""NodeOpenPending — held branch toggles are confirmed against the Hub's value."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from punt_lux.display.replica.node_open_pending import NodeOpenPending
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.kernel.connection_timing import CONNECTION_TIMING

if TYPE_CHECKING:
    import pytest


def _pending(state: WidgetState | None = None) -> NodeOpenPending:
    return NodeOpenPending(
        state if state is not None else WidgetState(TableStates()), "t"
    )


def test_confirm_returns_the_hubs_value_when_nothing_is_held() -> None:
    assert _pending().confirm("a", authoritative=True) is True


def test_confirm_returns_the_held_value_against_a_stale_hub_value() -> None:
    pending = _pending()
    pending.hold("a", is_open=True)
    assert pending.confirm("a", authoritative=False) is True


def test_confirm_releases_the_hold_when_the_hub_agrees_once_it_is_sent() -> None:
    pending = _pending()
    pending.hold("a", is_open=True)
    pending.toggle_left("a")
    assert pending.confirm("a", authoritative=True) is True
    assert pending.confirm("a", authoritative=False) is False


def test_confirm_leaves_other_branches_held() -> None:
    pending = _pending()
    pending.hold("a", is_open=True)
    pending.hold("b", is_open=True)
    pending.toggle_left("a")
    pending.confirm("a", authoritative=True)
    assert pending.confirm("b", authoritative=False) is True


def test_confirm_keeps_an_agreeing_hold_while_its_toggles_are_buffered() -> None:
    pending = _pending()
    pending.hold("a", is_open=True)
    pending.hold(
        "a", is_open=False
    )  # two toggles buffered; the Hub already shows closed
    pending.confirm("a", authoritative=False)
    pending.hold("a", is_open=True)  # a third, still behind the first two
    pending.toggle_left("a")  # the first leaves

    pending._state.reset_session_slots()

    assert pending.confirm("a", authoritative=False) is True  # the third is unsent


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_an_unsent_hold_older_than_the_buffer_bound_counts_as_ended(
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = _Clock()
    pending = NodeOpenPending(WidgetState(TableStates()), "t", clock)
    pending.hold("a", is_open=True)
    clock.now = CONNECTION_TIMING.hold_backstop + 1.0

    with caplog.at_level(logging.WARNING):
        assert pending.confirm("a", authoritative=False) is False
        assert pending.confirm("a", authoritative=False) is False

    assert caplog.text.count("no send or eviction reported for the toggle of") == 1
    assert "'a'" in caplog.text
    assert "'t'" in caplog.text
    assert f"after {clock.now:.1f}s" in caplog.text


def test_a_toggle_just_past_the_buffer_bound_keeps_its_hold() -> None:
    # The buffer may hold the toggle until its own bound passes and a flush runs;
    # the hold must not end first, or a toggle sent after it snaps the branch shut.
    clock = _Clock()
    pending = NodeOpenPending(WidgetState(TableStates()), "t", clock)
    pending.hold("a", is_open=True)
    clock.now = CONNECTION_TIMING.interaction_max_age + 0.01
    assert pending.confirm("a", authoritative=False) is True


def test_an_unsent_hold_inside_the_buffer_bound_stands() -> None:
    clock = _Clock()
    pending = NodeOpenPending(WidgetState(TableStates()), "t", clock)
    pending.hold("a", is_open=True)
    clock.now = CONNECTION_TIMING.interaction_max_age - 1.0
    assert pending.confirm("a", authoritative=False) is True
