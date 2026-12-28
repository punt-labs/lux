"""FocusRing: selection, history, input owner and pointer rules."""

from __future__ import annotations

import pytest

from punt_lux.display.tiling.focus_ring import FocusRing
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

HUB = HubId.stub()
A, B, C = (HubScopedKey(HUB, n) for n in "abc")


def ring_of(*frames: HubScopedKey) -> FocusRing:
    ring = FocusRing()
    for frame in frames:
        ring.select(frame)
    return ring


def test_a_new_ring_has_no_selection() -> None:
    assert FocusRing().history == ()


def test_select_makes_the_frame_selected_and_most_recent() -> None:
    ring = ring_of(A, B, C)
    assert ring.history[0] == C
    assert ring.history == (C, B, A)


def test_reselecting_moves_a_frame_to_the_front() -> None:
    ring = ring_of(A, B, C)
    ring.select(A)
    assert ring.history == (A, C, B)


def test_forget_selected_falls_to_most_recent_survivor() -> None:
    ring = ring_of(A, B, C)
    ring.forget(C)
    assert ring.history[0] == B


def test_forget_another_frame_keeps_the_selection() -> None:
    ring = ring_of(A, B, C)
    ring.forget(A)
    assert ring.history[0] == C


def test_forget_the_last_frame_leaves_no_selection() -> None:
    ring = ring_of(A)
    ring.forget(A)
    assert ring.history == ()


def test_forget_unknown_is_a_no_op() -> None:
    ring = ring_of(A)
    ring.forget(B)
    assert ring.history == (A,)


def test_tie_goes_to_most_recent() -> None:
    ring = ring_of(A, B, C)
    ring.select(A)
    assert ring.most_recent([B, C]) == C


def test_most_recent_prefers_a_selected_frame_over_a_never_selected_one() -> None:
    assert ring_of(B).most_recent([A, B]) == B


def test_most_recent_of_nothing_raises() -> None:
    with pytest.raises(ValueError, match="no candidates"):
        FocusRing().most_recent([])


def test_input_owner_is_the_selected_frame_when_it_accepts() -> None:
    ring = ring_of(A, B)
    assert ring.input_owner(lambda _f: True) == B


def test_input_owner_is_last_accepting_frame() -> None:
    ring = ring_of(A, B, C)  # A accepts; B and C (selected) do not
    assert ring.input_owner(lambda f: f == A) == A


def test_input_owner_is_none_when_no_frame_accepts() -> None:
    assert ring_of(A, B).input_owner(lambda _f: False) is None


def test_pointer_moves_selection_only_on_motion() -> None:
    ring = ring_of(A, B)
    assert not ring.pointer_over(A, moved=False, button_held=False, popup_open=False)
    assert ring.history[0] == B
    assert ring.pointer_over(A, moved=True, button_held=False, popup_open=False)
    assert ring.history[0] == A


def test_pointer_ignored_with_popup() -> None:
    ring = ring_of(A, B)
    assert not ring.pointer_over(A, moved=True, button_held=False, popup_open=True)
    assert ring.history[0] == B


def test_pointer_ignored_while_a_button_is_held() -> None:
    ring = ring_of(A, B)
    assert not ring.pointer_over(A, moved=True, button_held=True, popup_open=False)
    assert ring.history[0] == B


def test_a_successor_takes_its_predecessors_place_in_the_history() -> None:
    ring = ring_of(A, B, C)  # history: C, B, A
    before = ring.history
    heir = HubScopedKey(HubId("restarted.invalid", 9), B.local)
    ring.forget(B)
    ring.defer(heir)

    ring.inherit(before, [(B, heir)])

    assert ring.history == (C, heir, A)
