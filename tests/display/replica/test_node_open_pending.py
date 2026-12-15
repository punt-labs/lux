"""NodeOpenPending — held branch toggles are confirmed against the Hub's value."""

from __future__ import annotations

from punt_lux.display.replica.node_open_pending import NodeOpenPending
from punt_lux.display.replica.widget_state import WidgetState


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
