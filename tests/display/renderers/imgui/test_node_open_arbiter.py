"""NodeOpenArbiter — a toggle the user made is held per branch until the Hub agrees."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from punt_lux.display.evicted_compensation import CompensationTable
from punt_lux.display.renderers.imgui.node_open_arbiter import NodeOpenArbiter
from punt_lux.display.replica.node_open_pending import NodeOpenPending
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.wire.model.elements.tree_node import TreeNode
from punt_lux.wire.model.elements.tree_nodes import TreeNodes
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation


def _arbiter(state: WidgetState | None = None, element: str = "t") -> NodeOpenArbiter:
    return NodeOpenArbiter(
        state if state is not None else WidgetState(TableStates()), element
    )


def _tree(*branch_ids: str) -> TreeNodes:
    leaf = TreeNode(label="leaf", id="leaf")
    return TreeNodes(
        tuple(TreeNode(label=b, id=b, children=(leaf,)) for b in branch_ids)
    )


def test_painting_with_nothing_held_asks_the_tree_nothing() -> None:
    nodes = MagicMock(spec=TreeNodes)
    _arbiter().drop_gone(nodes)
    assert nodes.mock_calls == []


def test_a_tree_computes_its_branch_ids_once() -> None:
    nodes = _tree("a", "b")
    assert nodes.branch_ids is nodes.branch_ids


def test_with_holds_every_frame_reads_the_one_cached_set() -> None:
    nodes = _tree("a")
    arbiter = _arbiter()
    arbiter.note_pending("a", is_open=True)
    arbiter.drop_gone(nodes)
    first = nodes.branch_ids
    arbiter.drop_gone(nodes)
    assert nodes.branch_ids is first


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
    state = WidgetState(TableStates())
    _arbiter(state, "one").note_pending("a", is_open=True)
    assert _arbiter(state, "two").effective_open("a", authoritative=False) is False


def test_a_toggle_is_released_once_the_hub_shows_it_and_it_is_sent() -> None:
    state = WidgetState(TableStates())
    arbiter = _arbiter(state)
    arbiter.note_pending("a", is_open=True)
    NodeOpenPending(state, "t").toggle_left("a")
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
    arbiter.drop_gone(_tree("b"))
    assert arbiter.effective_open("a", authoritative=False) is False
    assert arbiter.effective_open("b", authoritative=False) is True


def test_a_lost_toggle_is_given_up_for_that_branch_only() -> None:
    state = WidgetState(TableStates())
    arbiter = _arbiter(state)
    arbiter.note_pending("a", is_open=True)
    arbiter.note_pending("b", is_open=True)
    lost = RemoteEventHandlerInvocation(
        element_id="t",
        action="node_toggled",
        event_kind="node_toggled",
        scene_id="s1",
        value={"node_id": "a", "open": True},
    )
    CompensationTable.for_kind("node_toggled").revert(state, lost)
    assert arbiter.effective_open("a", authoritative=False) is False
    assert arbiter.effective_open("b", authoritative=False) is True


def test_a_lost_toggle_with_a_malformed_value_releases_nothing_and_does_not_raise() -> (
    None
):
    state = WidgetState(TableStates())
    arbiter = _arbiter(state)
    arbiter.note_pending("a", is_open=True)
    lost = RemoteEventHandlerInvocation(
        element_id="t",
        action="node_toggled",
        event_kind="node_toggled",
        scene_id="s1",
        value={"open": True},
    )
    CompensationTable.for_kind("node_toggled").revert(state, lost)
    assert arbiter.effective_open("a", authoritative=False) is True


def _toggle(node: str, *, is_open: bool = True) -> RemoteEventHandlerInvocation:
    return RemoteEventHandlerInvocation(
        element_id="t",
        action="node_toggled",
        event_kind="node_toggled",
        scene_id="s1",
        value={"node_id": node, "open": is_open},
    )


def _sent(state: WidgetState, node: str, *, is_open: bool = True) -> None:
    CompensationTable.for_kind("node_toggled").left(
        state, _toggle(node, is_open=is_open)
    )


def test_a_push_before_the_toggle_is_sent_leaves_the_hold() -> None:
    # An agent update landing between the click and the send says nothing about
    # the toggle; ending the hold there would flick the branch back and forth.
    state = WidgetState(TableStates())
    _arbiter(state).note_pending("a", is_open=True)
    state.reset_session_slots()
    assert _arbiter(state).effective_open("a", authoritative=False) is True


def test_a_push_after_the_toggle_is_sent_ends_the_hold() -> None:
    state = WidgetState(TableStates())
    _arbiter(state).note_pending("a", is_open=True)
    _sent(state, "a")
    state.reset_session_slots()  # the Hub's answer: "a" stays closed
    assert _arbiter(state).effective_open("a", authoritative=False) is False


def test_a_hold_is_not_ended_by_the_push_it_was_sent_into() -> None:
    state = WidgetState(TableStates())
    _arbiter(state).note_pending("a", is_open=True)
    _sent(state, "a")
    assert _arbiter(state).effective_open("a", authoritative=False) is True


def test_a_hidden_branchs_hold_ends_with_the_push_after_its_send() -> None:
    # The user opened child "c", then collapsed its parent, so "c" is not painted
    # and is never confirmed frame by frame. The Hub's push still ends the hold.
    state = WidgetState(TableStates())
    _arbiter(state).note_pending("c", is_open=True)
    _sent(state, "c")
    state.reset_session_slots()
    # The Hub later closes "c" on its own; nothing holds it open when parent reopens.
    assert _arbiter(state).effective_open("c", authoritative=False) is False


def test_a_push_that_coalesces_the_toggle_away_still_ends_the_hold() -> None:
    # The Hub opened then closed the branch before the display looked: the push
    # carries the old value, which never equals the hold, yet it is the answer.
    state = WidgetState(TableStates())
    _arbiter(state).note_pending("a", is_open=True)
    _sent(state, "a")
    state.reset_session_slots()
    assert _arbiter(state).effective_open("a", authoritative=False) is False
    assert _arbiter(state).effective_open("a", authoritative=False) is False


def test_three_toggles_with_only_the_first_sent_keep_the_hold_through_a_push() -> None:
    # open, close, open: the first leaves while the other two are still buffered.
    state = WidgetState(TableStates())
    arbiter = _arbiter(state)
    for is_open in (True, False, True):
        arbiter.note_pending("a", is_open=is_open)
    _sent(state, "a")
    state.reset_session_slots()
    assert arbiter.effective_open("a", authoritative=False) is True


def test_the_hold_ends_with_the_push_after_the_last_of_three_toggles_is_sent() -> None:
    state = WidgetState(TableStates())
    arbiter = _arbiter(state)
    for is_open in (True, False, True):
        arbiter.note_pending("a", is_open=is_open)
    for _ in range(3):
        _sent(state, "a")
    state.reset_session_slots()
    assert arbiter.effective_open("a", authoritative=False) is False


def test_a_send_for_one_branch_leaves_the_others_unsent() -> None:
    state = WidgetState(TableStates())
    arbiter = _arbiter(state)
    arbiter.note_pending("a", is_open=True)
    arbiter.note_pending("b", is_open=True)
    _sent(state, "a")
    state.reset_session_slots()
    assert arbiter.effective_open("a", authoritative=False) is False
    assert arbiter.effective_open("b", authoritative=False) is True


def test_a_toggle_without_a_scene_still_names_its_branch() -> None:
    event = RemoteEventHandlerInvocation(
        element_id="t",
        action="node_toggled",
        event_kind="node_toggled",
        value={"node_id": "a", "open": True},
    )
    assert CompensationTable.for_kind("node_toggled").subject(event) == "a"


@pytest.mark.parametrize("value", [None, "a", {"open": True}, {"node_id": 3}])
def test_a_payload_that_names_no_branch_has_an_empty_subject(value: object) -> None:
    event = RemoteEventHandlerInvocation(
        element_id="t", action="node_toggled", event_kind="node_toggled", value=value
    )
    compensation = CompensationTable.for_kind("node_toggled")
    compensation.left(WidgetState(TableStates()), event)
    assert compensation.subject(event) == ""


def test_two_lost_toggles_each_release_their_own_branch() -> None:
    state = WidgetState(TableStates())
    arbiter = _arbiter(state)
    for node in ("a", "b"):
        arbiter.note_pending(node, is_open=True)
        CompensationTable.for_kind("node_toggled").revert(
            state,
            RemoteEventHandlerInvocation(
                element_id="t",
                action="node_toggled",
                event_kind="node_toggled",
                scene_id="s1",
                value={"node_id": node, "open": True},
            ),
        )
    assert arbiter.effective_open("a", authoritative=False) is False
    assert arbiter.effective_open("b", authoritative=False) is False
