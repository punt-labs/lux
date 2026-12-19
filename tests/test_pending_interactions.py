"""Unit tests for punt_lux.display.pending_interactions — the interaction buffer."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from punt_lux.display.connection.delivery_report import InteractionOutcome
from punt_lux.display.pending_interactions import PendingInteractions
from punt_lux.display.replica.retired_elements import RetiredElements
from punt_lux.wire.model import RemoteEventHandlerInvocation
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.display.connection.delivery_report import Delivery


def _retired(*element_ids: str) -> RetiredElements:
    """Return the ids a replaced scene lost, in a scene that names no event."""
    ids = frozenset(element_ids)
    return RetiredElements(HubScopedKey(HubId.stub(), "s1"), ids, "replaced")


def _event(
    element_id: str,
    *,
    kind: str = "clicked",
    scene_id: str = "s1",
    hub_token: str = HubId.stub().wire_token,
) -> RemoteEventHandlerInvocation:
    """Build a minimal interaction a stub Hub's scene painted."""
    return RemoteEventHandlerInvocation(
        element_id=element_id,
        action="click",
        event_kind=kind,
        ts=1.0,
        scene_id=scene_id,
        hub_token=hub_token,
    )


def _deliver(
    buf: PendingInteractions, events: Sequence[RemoteEventHandlerInvocation]
) -> None:
    """Report ``events`` sent by the connection thread, as it names them by key."""
    keys = {id(e) for e in events}
    sent = [
        InteractionOutcome(held.key, "sent")
        for held in buf.offerable(now=1_000.0)
        if id(held.event) in keys
    ]
    buf.apply_outcomes(sent, now=1_000.0)


def _ids(events: Sequence[RemoteEventHandlerInvocation]) -> list[str]:
    return [ev.element_id for ev in events]


class TestAdmitAndDeliver:
    """Admitted interactions are readable in order and dropped by identity."""

    def test_admit_then_pending_events_preserves_order(self) -> None:
        buf = PendingInteractions(max_age=3.0, max_count=128)
        assert buf.pending_events() == []  # empty before anything is admitted
        buf.admit([_event("a"), _event("b")], now=100.0)
        assert not buf.is_empty
        assert _ids(buf.pending_events()) == ["a", "b"]

    def test_a_sent_report_drops_the_delivered_events(self) -> None:
        buf = PendingInteractions(max_age=3.0, max_count=128)
        a, b, c = _event("a"), _event("b"), _event("c")
        buf.admit([a, b, c], now=100.0)
        _deliver(buf, [a, b])  # a and b delivered
        assert _ids(buf.pending_events()) == ["c"]

    def test_a_sent_report_keeps_a_skipped_event_mid_stream(self) -> None:
        # A deferred event (its Hub absent) is skipped by delivery and NOT in the
        # sent set; settling only the sent ones leaves it held, so a
        # truly-gone Hub's click never sweeps out a deliverable one behind it.
        buf = PendingInteractions(max_age=3.0, max_count=128)
        deferred, delivered = _event("deferred"), _event("delivered")
        buf.admit([deferred, delivered], now=100.0)
        _deliver(buf, [delivered])  # only the delivered one leaves
        assert _ids(buf.pending_events()) == ["deferred"]  # the skipped one survives

    def test_reconnect_delivers_the_whole_gap_in_order(self) -> None:
        buf = PendingInteractions(max_age=3.0, max_count=128)
        # Clicks land across a no-client gap, each admitted on its own frame.
        buf.admit([_event("c1")], now=100.0)
        buf.admit([_event("c2")], now=100.5)
        buf.admit([_event("c3")], now=101.0)
        events = buf.pending_events()
        assert _ids(events) == ["c1", "c2", "c3"]
        _deliver(buf, events)  # a reconnect delivers them all
        assert buf.is_empty


class TestExpire:
    """Aged or overflowed interactions are returned for compensation."""

    def test_expire_evicts_aged_leaving_fresh(self) -> None:
        buf = PendingInteractions(max_age=3.0, max_count=128)
        buf.admit([_event("stale")], now=100.0)
        buf.admit([_event("fresh")], now=104.0)
        evicted = buf.expire(now=104.0)  # stale is 4s old, past the 3s bound
        assert _ids(evicted.lost) == ["stale"]
        assert _ids(evicted.compensable) == ["stale"]  # nothing newer holds it
        assert _ids(buf.pending_events()) == ["fresh"]

    def test_expire_evicts_overflow_oldest_first(self) -> None:
        buf = PendingInteractions(max_age=100.0, max_count=2)
        buf.admit([_event("old"), _event("mid"), _event("new")], now=100.0)
        evicted = buf.expire(now=100.0)
        assert _ids(evicted.lost) == ["old"]  # oldest pushed out past the cap
        assert _ids(buf.pending_events()) == ["mid", "new"]

    def test_age_survives_a_discard_so_a_stalled_frame_still_expires(self) -> None:
        # A held event keeps its original age across a discard, so a later frame
        # -- even one stalled long past the bound -- still expires it and does
        # not carry it forever.
        buf = PendingInteractions(max_age=3.0, max_count=128)
        delivered, held = _event("delivered"), _event("held")
        buf.admit([delivered, held], now=100.0)
        _deliver(buf, [delivered])  # "delivered" landed; "held" kept held_at=100
        assert _ids(buf.pending_events()) == ["held"]
        evicted = buf.expire(now=110.0)  # the stalled next frame arrives 10s later
        assert _ids(evicted.lost) == ["held"]  # aged out on its original clock
        assert buf.is_empty

    def test_an_eviction_a_still_held_gesture_supersedes_is_not_compensable(
        self,
    ) -> None:
        # Two quick toggles of one header: the first ages out while the second is
        # still held. The split is taken against the buffer as it stands, so the
        # older eviction owes nothing -- the second toggle is still speaking.
        buf = PendingInteractions(max_age=3.0, max_count=128)
        buf.admit([_event("h", kind="header_toggled")], now=100.0)
        buf.admit([_event("h", kind="header_toggled")], now=103.5)
        evicted = buf.expire(now=104.0)  # the first is 4s old
        assert _ids(evicted.lost) == ["h"]
        assert evicted.compensable == ()
        assert _ids(buf.pending_events()) == ["h"]  # the second toggle still held

    def test_a_gesture_lost_whole_compensates_its_last_eviction_only(self) -> None:
        # Both toggles age out together: nothing is left speaking for the header,
        # so the newest eviction -- and only it -- hands the latch back.
        buf = PendingInteractions(max_age=3.0, max_count=128)
        buf.admit([_event("h", kind="header_toggled")], now=100.0)
        buf.admit([_event("h", kind="header_toggled")], now=100.5)
        evicted = buf.expire(now=110.0)
        assert _ids(evicted.lost) == ["h", "h"]
        assert evicted.compensable == (evicted.lost[-1],)
        assert buf.is_empty


class TestBulkEviction:
    """Clear and stale-element sweeps evict held interactions for compensation."""

    def test_evict_all_returns_everything_and_empties(self) -> None:
        buf = PendingInteractions(max_age=3.0, max_count=128)
        buf.admit([_event("a"), _event("b")], now=100.0)
        evicted = buf.evict_all()  # the display was cleared
        assert _ids(evicted.lost) == ["a", "b"]
        assert _ids(evicted.compensable) == ["a", "b"]  # nothing survives to hold
        assert buf.is_empty

    def test_discard_elements_removes_matching_preserving_order(self) -> None:
        buf = PendingInteractions(max_age=3.0, max_count=128)
        buf.admit([_event("keep1"), _event("gone"), _event("keep2")], now=100.0)
        removed = buf.discard_elements(_retired("gone"))  # element was replaced away
        assert _ids(removed.lost) == ["gone"]
        assert _ids(removed.compensable) == ["gone"]  # the element took all of them
        assert _ids(buf.pending_events()) == ["keep1", "keep2"]  # order preserved


class TestDrainElements:
    """A removed element's queued and held interactions leave together."""

    def test_queued_and_held_interactions_of_the_element_both_come_back_lost(
        self,
    ) -> None:
        buf = PendingInteractions(max_age=3.0, max_count=128)
        buf.admit([_event("keep"), _event("gone")], now=100.0)
        queue = [_event("gone"), _event("keep2")]

        survivors, evicted = buf.drain_elements(queue, _retired("gone"))

        assert _ids(survivors) == ["keep2"]
        assert _ids(evicted.lost) == ["gone", "gone"]
        assert _ids(buf.pending_events()) == ["keep"]


class TestDrainIsScopedToItsScene:
    """Two Hubs can hold the same scene id and element id; a drain names one."""

    def test_hub_a_losing_an_element_does_not_drain_hub_b_s_toggle(self) -> None:
        buf = PendingInteractions(max_age=3.0, max_count=128)
        hub_a, hub_b = HubId("host-a", 1), HubId("host-b", 2)
        on_b = _event(
            "files", kind="node_toggled", scene_id="main", hub_token=hub_b.wire_token
        )
        buf.admit([on_b], now=100.0)
        files = frozenset({"files"})
        lost_on_a = RetiredElements(HubScopedKey(hub_a, "main"), files, "replaced")

        survivors, evicted = buf.drain_elements([], lost_on_a)

        assert evicted.lost == ()
        assert buf.pending_events() == [on_b]
        assert survivors == []


class TestOfferAndSettle:
    """An offered interaction stays held, unaged out, until its fate is reported."""

    def test_each_admitted_event_is_offered_under_its_own_key(self) -> None:
        buf = PendingInteractions(max_age=3.0, max_count=128)
        buf.admit([_event("a"), _event("b")], now=100.0)
        offers = buf.offerable(100.0)
        assert [(o.key, o.event.element_id) for o in offers] == [(0, "a"), (1, "b")]

    def test_an_event_in_flight_is_not_offered_again(self) -> None:
        buf = PendingInteractions(max_age=3.0, max_count=128)
        buf.admit([_event("a"), _event("b")], now=100.0)
        buf.mark_in_flight([0])
        assert _ids([o.event for o in buf.offerable(100.0)]) == ["b"]

    def test_a_sent_event_leaves_the_buffer(self) -> None:
        buf = PendingInteractions(max_age=3.0, max_count=128)
        buf.admit([_event("a")], now=100.0)
        buf.mark_in_flight([0])
        buf.apply_outcomes((InteractionOutcome(0, "sent"),), now=100.1)
        assert buf.is_empty

    def test_a_dropped_event_leaves_the_buffer_and_is_compensated(self) -> None:
        buf = PendingInteractions(max_age=3.0, max_count=128)
        buf.admit([_event("a")], now=100.0)
        buf.mark_in_flight([0])
        evicted = buf.apply_outcomes((InteractionOutcome(0, "dropped"),), now=100.1)
        assert buf.is_empty
        assert _ids(evicted.lost) == ["a"]

    @pytest.mark.parametrize("delivery", ["deferred", "refused"])
    def test_a_deferred_event_is_held_and_offered_again_after_the_backoff(
        self, delivery: Delivery
    ) -> None:
        buf = PendingInteractions(max_age=3.0, max_count=128, retry_after=0.5)
        buf.admit([_event("a")], now=100.0)
        buf.mark_in_flight([0])
        buf.apply_outcomes((InteractionOutcome(0, delivery),), now=100.1)
        assert buf.offerable(100.3) == []
        assert _ids([o.event for o in buf.offerable(100.6)]) == ["a"]

    def test_an_event_in_flight_is_not_aged_out(self) -> None:
        buf = PendingInteractions(max_age=3.0, max_count=128)
        buf.admit([_event("a"), _event("b")], now=100.0)
        buf.mark_in_flight([0])
        evicted = buf.expire(200.0)
        assert _ids(evicted.lost) == ["b"]
        assert len(buf) == 1

    def test_an_event_in_flight_survives_its_element_being_retired(self) -> None:
        buf = PendingInteractions(max_age=3.0, max_count=128)
        buf.admit([_event("a")], now=100.0)
        buf.mark_in_flight([0])
        evicted = buf.discard_elements(_retired("a"))
        assert evicted.lost == ()
        assert len(buf) == 1

    def test_an_outcome_for_an_unknown_key_is_ignored(self) -> None:
        buf = PendingInteractions(max_age=3.0, max_count=128)
        buf.admit([_event("a")], now=100.0)
        buf.apply_outcomes((InteractionOutcome(99, "sent"),), now=100.1)
        assert len(buf) == 1
