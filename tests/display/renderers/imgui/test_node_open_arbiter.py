"""NodeOpenArbiter — a toggle the user made is held per branch until the Hub agrees."""

from __future__ import annotations

import pytest

from punt_lux.display.evicted_compensation import CompensationTable
from punt_lux.display.renderers.imgui.node_open_arbiter import NodeOpenArbiter
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.wire.model.interaction_errors import WrongKindError
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation


def _arbiter(state: WidgetState | None = None, element: str = "t") -> NodeOpenArbiter:
    return NodeOpenArbiter(state if state is not None else WidgetState(), element)


def test_with_nothing_pending_the_hubs_value_wins() -> None:
    arbiter = _arbiter()
    assert arbiter.effective_open("a", authoritative=True) is True
    assert arbiter.effective_open("a", authoritative=False) is False


def test_a_pending_toggle_is_held_against_a_stale_hub_value() -> None:
    arbiter = _arbiter()
    arbiter.note_pending("a", is_open=True)
    assert arbiter.effective_open("a", authoritative=False) is True


def test_a_pending_toggle_holds_for_its_own_branch_only() -> None:
    arbiter = _arbiter()
    arbiter.note_pending("a", is_open=True)
    assert arbiter.effective_open("b", authoritative=False) is False


def test_a_pending_toggle_does_not_leak_into_another_element() -> None:
    state = WidgetState()
    _arbiter(state, "one").note_pending("a", is_open=True)
    assert _arbiter(state, "two").effective_open("a", authoritative=False) is False


def test_a_toggle_is_released_once_the_hub_shows_it() -> None:
    arbiter = _arbiter()
    arbiter.note_pending("a", is_open=True)
    assert arbiter.effective_open("a", authoritative=True) is True
    # The Hub later closes the branch on its own: nothing holds it open now.
    assert arbiter.effective_open("a", authoritative=False) is False


def test_a_push_confirming_one_branch_leaves_the_others_pending() -> None:
    arbiter = _arbiter()
    arbiter.note_pending("a", is_open=True)
    arbiter.note_pending("b", is_open=True)
    assert arbiter.effective_open("a", authoritative=True) is True  # Hub confirms a
    assert arbiter.effective_open("b", authoritative=False) is True  # b still held


def test_a_branch_that_no_longer_exists_loses_its_pending_toggle() -> None:
    arbiter = _arbiter()
    arbiter.note_pending("a", is_open=True)
    arbiter.note_pending("b", is_open=True)
    arbiter.drop_gone(frozenset({"b"}))
    assert arbiter.effective_open("a", authoritative=False) is False
    assert arbiter.effective_open("b", authoritative=False) is True


def test_a_lost_toggle_is_given_up_for_that_branch_only() -> None:
    state = WidgetState()
    arbiter = _arbiter(state)
    arbiter.note_pending("a", is_open=True)
    arbiter.note_pending("b", is_open=True)
    lost = RemoteEventHandlerInvocation(
        element_id="t",
        action="node_toggled",
        event_kind="node_toggled",
        value={"node_id": "a", "open": True},
    )
    CompensationTable.for_kind("node_toggled").revert(state, lost)
    assert arbiter.effective_open("a", authoritative=False) is False
    assert arbiter.effective_open("b", authoritative=False) is True


def test_a_lost_toggle_with_a_malformed_value_raises() -> None:
    lost = RemoteEventHandlerInvocation(
        element_id="t",
        action="node_toggled",
        event_kind="node_toggled",
        value={"open": True},
    )
    with pytest.raises(WrongKindError, match="node_id"):
        CompensationTable.for_kind("node_toggled").revert(WidgetState(), lost)


def test_a_push_that_answers_against_the_toggle_releases_it() -> None:
    state = WidgetState()
    _arbiter(state).note_pending("a", is_open=True)
    state.reset_session_slots()  # the Hub's answer: "a" stays closed
    assert _arbiter(state).effective_open("a", authoritative=False) is False


def test_a_hidden_branchs_toggle_ends_with_the_next_push() -> None:
    # The user opened child "c", then collapsed its parent, so "c" is not painted
    # and is never confirmed frame by frame. The Hub's push still ends the hold.
    state = WidgetState()
    _arbiter(state).note_pending("c", is_open=True)
    state.reset_session_slots()
    # The Hub later closes "c" on its own; nothing holds it open when parent reopens.
    assert _arbiter(state).effective_open("c", authoritative=False) is False
