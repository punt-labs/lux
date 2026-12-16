"""NodeOpenPending — held branch toggles are confirmed against the Hub's value."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from punt_lux.display.replica.node_open_pending import NodeOpenPending
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.kernel.connection_timing import CONNECTION_TIMING

if TYPE_CHECKING:
    import pytest


def _pending(state: WidgetState | None = None) -> NodeOpenPending:
    return NodeOpenPending(state if state is not None else WidgetState(), "t")


def test_confirm_returns_the_hubs_value_when_nothing_is_held() -> None:
    assert _pending().confirm("a", authoritative=True) is True


def test_confirm_returns_the_held_value_against_a_stale_hub_value() -> None:
    pending = _pending()
    pending.hold("a", is_open=True)
    assert pending.confirm("a", authoritative=False) is True


def test_confirm_releases_the_hold_when_the_hub_agrees() -> None:
    pending = _pending()
    pending.hold("a", is_open=True)
    assert pending.confirm("a", authoritative=True) is True
    assert pending.confirm("a", authoritative=False) is False


def test_confirm_leaves_other_branches_held() -> None:
    pending = _pending()
    pending.hold("a", is_open=True)
    pending.hold("b", is_open=True)
    pending.confirm("a", authoritative=True)
    assert pending.confirm("b", authoritative=False) is True


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_an_unsent_hold_older_than_the_buffer_bound_counts_as_ended(
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = _Clock()
    pending = NodeOpenPending(WidgetState(), "t", clock)
    pending.hold("a", is_open=True)
    clock.now = CONNECTION_TIMING.interaction_max_age + 1.0

    with caplog.at_level(logging.WARNING):
        assert pending.confirm("a", authoritative=False) is False
        assert pending.confirm("a", authoritative=False) is False

    assert caplog.text.count("never sent or evicted") == 1
    assert "'a'" in caplog.text
    assert "'t'" in caplog.text


def test_an_unsent_hold_inside_the_buffer_bound_stands() -> None:
    clock = _Clock()
    pending = NodeOpenPending(WidgetState(), "t", clock)
    pending.hold("a", is_open=True)
    clock.now = CONNECTION_TIMING.interaction_max_age - 1.0
    assert pending.confirm("a", authoritative=False) is True
