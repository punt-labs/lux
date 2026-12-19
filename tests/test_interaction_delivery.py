"""Unit tests for InteractionDelivery -- the display's outbound interaction leg.

The render thread offers each held interaction to the connection thread, which
routes it to the Hub its token names (``OutboxApplier``) and reports what became
of it. These tests cover the offer, the settling of the report -- sent, dropped,
deferred, refused -- and the eviction compensation for every interaction kind that
latches display-side state.
"""

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

from punt_lux.display.connection.delivery_report import (
    Delivery,
    InteractionOutcome,
)
from punt_lux.display.connection.outbound import Interaction
from punt_lux.display.evictions import Evictions
from punt_lux.display.handoff import Handoff
from punt_lux.display.interaction_delivery import InteractionDelivery
from punt_lux.display.pending_interactions import PendingInteractions
from punt_lux.display.replica import WidgetState
from punt_lux.display.replica.eviction_compensator import EvictionCompensator
from punt_lux.display.replica.node_open_pending import NodeOpenPending
from punt_lux.display.replica.popup_ledger import PopupLedger, PopupSlot, PopupState
from punt_lux.display.replica.table_states import TableStates
from punt_lux.wire.model import RemoteEventHandlerInvocation
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId

if TYPE_CHECKING:
    import pytest


_HUB_A_TOKEN = "hub-a"


def _build(*, scenes: MagicMock | None = None) -> tuple[InteractionDelivery, Handoff]:
    handoff = Handoff.detached()
    delivery = InteractionDelivery(
        handoff=handoff, scenes=scenes if scenes is not None else MagicMock()
    )
    return delivery, handoff


def _offered(handoff: Handoff) -> list[Interaction]:
    """Return what the render thread has offered the connection thread, in order."""
    return [i for i in handoff.outbox.drain() if isinstance(i, Interaction)]


def _flush(
    delivery: InteractionDelivery,
    pending: PendingInteractions,
    handoff: Handoff,
    *,
    now: float = 100.0,
) -> list[Interaction]:
    """Offer what is due, as a frame's flush does, and return the offers."""
    delivery.offer_due(pending, now)
    return _offered(handoff)


def _report(
    delivery: InteractionDelivery,
    pending: PendingInteractions,
    offers: list[Interaction],
    delivery_of: Delivery,
    *,
    now: float = 100.0,
) -> Evictions:
    """Settle ``offers`` as the connection thread reported them ``delivery_of``."""
    return delivery.apply_outcomes(
        pending, [InteractionOutcome(o.key, delivery_of) for o in offers], now
    )


def _compensator(
    *, widget_state: WidgetState | None = None, popups: PopupLedger | None = None
) -> EvictionCompensator:
    return EvictionCompensator(
        widget_state_for=lambda _scene_id, _token: widget_state,
        popups=popups or PopupLedger(),
    )


def _evicted(
    event_kind: str,
    element_id: str,
    scene_id: str | None = "s1",
    value: object = None,
    hub_token: str | None = _HUB_A_TOKEN,
) -> RemoteEventHandlerInvocation:
    """Return an invocation of ``event_kind`` as the pending buffer held it."""
    return RemoteEventHandlerInvocation(
        element_id=element_id,
        action="changed",
        event_kind=event_kind,
        scene_id=scene_id,
        ts=1.0,
        value=value,
        hub_token=hub_token,
    )


def _bound_for(hub: HubId, value: int) -> RemoteEventHandlerInvocation:
    """Return a close of showing ``value`` addressed to ``hub``."""
    return dataclasses.replace(
        _evicted("modal_closed", "m", value=value), hub_token=hub.wire_token
    )


def _lost(*events: RemoteEventHandlerInvocation) -> Evictions:
    """Return ``events`` as the buffer reports them with nothing left holding."""
    return Evictions.of(events, ())


def _aged_out_while_newer_held(
    event_kind: str, element_id: str
) -> tuple[Evictions, PendingInteractions]:
    """Age one gesture out of a real buffer while a second one is still held.

    The user interacts twice in quick succession -- two toggles of a header, two
    tab switches, two commits of an edit -- and the first ages out before the
    Hub answers. The buffer is the real one, so the split under test is the one
    the display's flush actually produces.
    """
    buf = PendingInteractions(max_age=3.0, max_count=128)
    buf.admit([_evicted(event_kind, element_id)], now=100.0)
    buf.admit([_evicted(event_kind, element_id)], now=103.5)
    return buf.expire(now=104.0), buf


def _click(
    element_id: str = "b", hub_token: str | None = _HUB_A_TOKEN
) -> RemoteEventHandlerInvocation:
    return RemoteEventHandlerInvocation(
        element_id=element_id, action="click", ts=1.0, hub_token=hub_token
    )


class TestOffer:
    def test_each_due_interaction_is_offered_with_its_hub_token_in_order(self) -> None:
        delivery, handoff = _build()
        pending = PendingInteractions()
        first, second = _click("a", "hub-a"), _click("b", "hub-b")
        pending.admit([first, second], now=100.0)

        offers = _flush(delivery, pending, handoff)

        assert [(o.hub_token, o.event) for o in offers] == [
            ("hub-a", first),
            ("hub-b", second),
        ]

    def test_a_menu_click_is_offered_naming_its_declared_hub_and_no_scene(
        self,
    ) -> None:
        delivery, handoff = _build()
        pending = PendingInteractions()
        event = RemoteEventHandlerInvocation(
            element_id="m", action="menu", ts=1.0, hub_token="hub-a"
        )
        pending.admit([event], now=100.0)

        (offer,) = _flush(delivery, pending, handoff)

        assert (offer.hub_token, offer.event.scene_id) == ("hub-a", None)

    def test_a_popup_close_is_offered_to_the_hub_it_names_not_the_scene_owner(
        self,
    ) -> None:
        # Two Hubs hold scene "s1". The close names Hub B by token, so only B's
        # connection may receive it: the offer carries that token and nothing else
        # to route by.
        delivery, handoff = _build()
        pending = PendingInteractions()
        event = _evicted("modal_closed", "m", value=1, hub_token="hub-b")
        pending.admit([event], now=100.0)

        (offer,) = _flush(delivery, pending, handoff)

        assert offer.hub_token == "hub-b"

    def test_an_interaction_in_flight_is_not_offered_again(self) -> None:
        delivery, handoff = _build()
        pending = PendingInteractions()
        pending.admit([_click()], now=100.0)
        _flush(delivery, pending, handoff)

        assert _flush(delivery, pending, handoff, now=100.5) == []

    def test_a_scene_less_hub_less_event_is_offered_naming_no_hub(self) -> None:
        # Unroutable now and forever: the connection thread reports it dropped.
        delivery, handoff = _build()
        pending = PendingInteractions()
        pending.admit([_click(hub_token=None)], now=100.0)

        (offer,) = _flush(delivery, pending, handoff)

        assert offer.hub_token is None


class TestSettle:
    def test_a_sent_interaction_leaves_the_buffer(self) -> None:
        delivery, handoff = _build()
        pending = PendingInteractions()
        pending.admit([_click()], now=100.0)
        offers = _flush(delivery, pending, handoff)

        evicted = _report(delivery, pending, offers, "sent")

        assert (pending.is_empty, evicted.lost) == (True, ())

    def test_a_dropped_interaction_leaves_the_buffer_and_is_compensated(self) -> None:
        delivery, handoff = _build()
        pending = PendingInteractions()
        event = _click(hub_token=None)
        pending.admit([event], now=100.0)
        offers = _flush(delivery, pending, handoff)

        evicted = _report(delivery, pending, offers, "dropped")

        assert (pending.is_empty, list(evicted.lost)) == (True, [event])

    def test_a_deferred_interaction_is_held_not_dropped(self) -> None:
        # The declared Hub is absent this instant -- perhaps mid-reconnect -- so
        # the click stays held for a reconnect within the window.
        delivery, handoff = _build()
        pending = PendingInteractions()
        event = RemoteEventHandlerInvocation(
            element_id="m", action="menu", ts=1.0, hub_token="absent-hub"
        )
        pending.admit([event], now=100.0)
        offers = _flush(delivery, pending, handoff)

        evicted = _report(delivery, pending, offers, "deferred")

        assert (pending.pending_events(), evicted.lost) == ([event], ())

    def test_a_deferred_event_does_not_stall_a_later_deliverable_one(self) -> None:
        delivery, handoff = _build()
        pending = PendingInteractions()
        deferred, deliverable = _click("m1", "absent-hub"), _click("m2", "hub-a")
        pending.admit([deferred, deliverable], now=100.0)
        first, second = _flush(delivery, pending, handoff)

        delivery.apply_outcomes(
            pending,
            [
                InteractionOutcome(first.key, "deferred"),
                InteractionOutcome(second.key, "sent"),
            ],
            100.0,
        )

        assert pending.pending_events() == [deferred]  # only the deliverable left

    def test_a_refused_interaction_stays_held_in_order_to_be_offered_again(
        self,
    ) -> None:
        # The client's buffer is full (a spent budget, a slow peer): every offer
        # stays held, none lost, and goes out again in the same order.
        delivery, handoff = _build()
        pending = PendingInteractions(retry_after=0.0)
        first, second = _click("a"), _click("b")
        pending.admit([first, second], now=100.0)
        offers = _flush(delivery, pending, handoff)
        _report(delivery, pending, offers, "refused")

        again = _flush(delivery, pending, handoff, now=100.1)

        assert [o.event for o in again] == [first, second]

    def test_a_delivered_prefix_leaves_before_a_refusal(self) -> None:
        delivery, handoff = _build()
        pending = PendingInteractions()
        first, second = _click("a", "hub-a"), _click("b", "hub-b")
        pending.admit([first, second], now=100.0)
        one, two = _flush(delivery, pending, handoff)

        delivery.apply_outcomes(
            pending,
            [
                InteractionOutcome(one.key, "sent"),
                InteractionOutcome(two.key, "refused"),
            ],
            100.0,
        )

        assert pending.pending_events() == [second]

    def test_a_menu_click_survives_its_hubs_reconnect(self) -> None:
        # The Hub is absent at the first flush -- the click is deferred and kept,
        # not dropped -- then it reconnects and the held click is delivered. This
        # is the reconnect-window case the deferral exists to close.
        delivery, handoff = _build()
        pending = PendingInteractions(retry_after=0.0)
        event = RemoteEventHandlerInvocation(
            element_id="m", action="menu", ts=1.0, hub_token="hub-a"
        )
        pending.admit([event], now=100.0)
        offers = _flush(delivery, pending, handoff)
        evicted = _report(delivery, pending, offers, "deferred")
        assert (evicted.lost, pending.pending_events()) == ((), [event])  # still held

        again = _flush(delivery, pending, handoff, now=100.1)  # hub-a is back
        _report(delivery, pending, again, "sent", now=100.1)

        assert [o.event for o in again] == [event]
        assert pending.is_empty  # delivered on reconnect, no longer held

    def test_a_deferred_menu_click_ages_out_when_its_hub_never_returns(self) -> None:
        # A truly-departed Hub's click is held only for the bounded window; once
        # it ages out the buffer gives it up. A menu click latches nothing, so
        # compensating the aged-out click is a harmless no-op (it must not raise).
        delivery, handoff = _build()
        pending = PendingInteractions(max_age=3.0)
        event = RemoteEventHandlerInvocation(
            element_id="m", action="menu", ts=1.0, hub_token="gone-hub"
        )
        pending.admit([event], now=100.0)
        offers = _flush(delivery, pending, handoff)
        _report(delivery, pending, offers, "deferred")
        assert pending.pending_events() == [event]  # held at first

        _compensator().compensate(pending.expire(now=104.0))  # past max_age

        assert pending.is_empty

    def test_a_sent_toggle_gives_its_hold_up_to_the_next_push(self) -> None:
        ws = WidgetState(TableStates())
        scenes = MagicMock()
        scenes.widget_state_for.return_value = ws
        delivery, handoff = _build(scenes=scenes)
        pending = NodeOpenPending(ws, "tree")
        pending.hold("a", is_open=True)
        held = PendingInteractions()
        held.admit([_node_toggled("a")], now=100.0)
        offers = _flush(delivery, held, handoff)

        _report(delivery, held, offers, "sent")
        ws.reset_session_slots()

        assert pending.confirm("a", authoritative=False) is False

    def test_a_refused_toggle_keeps_its_hold_through_a_push(self) -> None:
        ws = WidgetState(TableStates())
        scenes = MagicMock()
        scenes.widget_state_for.return_value = ws
        delivery, handoff = _build(scenes=scenes)
        pending = NodeOpenPending(ws, "tree")
        pending.hold("a", is_open=True)
        held = PendingInteractions()
        held.admit([_node_toggled("a")], now=100.0)
        offers = _flush(delivery, held, handoff)

        _report(delivery, held, offers, "refused")
        ws.reset_session_slots()

        assert pending.confirm("a", authoritative=False) is True

    def test_a_report_for_an_interaction_no_longer_held_is_ignored(self) -> None:
        delivery, _ = _build()
        pending = PendingInteractions()

        evicted = delivery.apply_outcomes(
            pending, [InteractionOutcome(99, "sent")], 100.0
        )

        assert (pending.is_empty, evicted.lost) == (True, ())


class TestCompensateEvicted:
    """Every kind that latches display-side state gives that latch up on eviction.

    An evicted interaction never reaches the Hub, so no answer for it will ever
    arrive: whatever the display latched when it fired would render forever
    against an unchanged Hub. Eviction is a rejection that never got said, and
    each kind below drops what it was holding so the next frame renders the Hub's
    value.
    """

    def test_evicted_modal_close_reopens_the_popup(self) -> None:
        # A close that never reached the Hub leaves the Hub's modal open, so the
        # popup the user dismissed waits to open again.
        hub = HubId("hub.example.com", 1)
        popups = PopupLedger()
        slot = popups.slot(HubScopedKey(hub, "s1"), "m")
        slot.show(0, 1, 1, lambda _scene: None, 5)
        slot.close()
        delivery = _compensator(popups=popups)

        delivery.compensate(_lost(_bound_for(hub, value=5)))

        assert slot.state is PopupState.WAIT

    def test_evicted_modal_close_leaves_another_hubs_closing_popup_alone(
        self,
    ) -> None:
        # Two Hubs can each hold scene "s1" with a modal "m". The lost close was
        # bound for Hub A; Hub B's dismissed popup is still waiting on its answer.
        hub_a, hub_b = HubId("a.example.com", 1), HubId("b.example.com", 1)
        popups = PopupLedger()
        slot_a = popups.slot(HubScopedKey(hub_a, "s1"), "m")
        slot_b = popups.slot(HubScopedKey(hub_b, "s1"), "m")
        for slot in (slot_a, slot_b):
            slot.show(0, 1, 1, lambda _scene: None, 5)
            slot.close()
        delivery = _compensator(popups=popups)

        delivery.compensate(_lost(_bound_for(hub_a, value=5)))

        assert (slot_a.state, slot_b.state) == (PopupState.WAIT, PopupState.CLOSING)

    def test_a_lost_close_gives_back_only_the_popup_of_the_hub_it_names(self) -> None:
        # Both Hubs hold scene "s1" with popup "m" at showing 1; the lost close's
        # token says Hub B.
        hub_a, hub_b = HubId("a.example.com", 1), HubId("b.example.com", 1)
        popups = PopupLedger()
        slots: dict[HubId, PopupSlot] = {}
        for hub in (hub_a, hub_b):
            slots[hub] = popups.slot(HubScopedKey(hub, "s1"), "m")
            slots[hub].show(0, 1, 1, lambda _scene: None, 1)
            slots[hub].close()
        delivery = _compensator(
            popups=popups,
        )
        lost = _evicted("modal_closed", "m", value=1)
        lost = dataclasses.replace(lost, hub_token=hub_b.wire_token)

        delivery.compensate(_lost(lost))

        assert slots[hub_a].state is PopupState.CLOSING
        assert slots[hub_b].state is PopupState.WAIT

    def test_a_lost_close_of_a_vanished_hub_gives_back_only_that_hubs_popup(
        self,
    ) -> None:
        # Hub B's connection is gone (no fd for its token), yet its lost close must
        # still give back B's popup and leave A's shut.
        hub_a, hub_b = HubId("a.example.com", 1), HubId("b.example.com", 1)
        popups = PopupLedger()
        slots: dict[HubId, PopupSlot] = {}
        for hub in (hub_a, hub_b):
            slots[hub] = popups.slot(HubScopedKey(hub, "s1"), "m")
            slots[hub].show(0, 1, 1, lambda _scene: None, 1)
            slots[hub].close()
        delivery = _compensator(popups=popups)
        lost = dataclasses.replace(
            _evicted("modal_closed", "m", value=1), hub_token=hub_b.wire_token
        )

        delivery.compensate(_lost(lost))

        assert slots[hub_a].state is PopupState.CLOSING
        assert slots[hub_b].state is PopupState.WAIT

    def test_two_hubs_closes_of_one_scene_are_each_compensated(self) -> None:
        events = [
            dataclasses.replace(_evicted("modal_closed", "m", value=1), hub_token=tok)
            for tok in ("hub-a", "hub-b")
        ]

        assert Evictions.of(events, ()).compensable == tuple(events)

    def test_evicted_close_of_an_older_showing_leaves_the_newer_one_closing(
        self,
    ) -> None:
        # Showing 5's close was queued, showing 6 arrived and was dismissed too;
        # losing the old close must not give the new showing's dismissal back.
        hub = HubId("hub.example.com", 1)
        popups = PopupLedger()
        slot = popups.slot(HubScopedKey(hub, "s1"), "m")
        slot.show(0, 1, 1, lambda _scene: None, 6)
        slot.close()
        delivery = _compensator(popups=popups)

        delivery.compensate(_lost(_bound_for(hub, value=5)))

        assert slot.state is PopupState.CLOSING

    def test_an_unmatched_lost_close_is_logged(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        hub = HubId("hub.example.com", 1)
        popups = PopupLedger()
        slot = popups.slot(HubScopedKey(hub, "s1"), "m")
        slot.show(0, 1, 1, lambda _scene: None, 6)
        slot.close()
        delivery = _compensator(popups=popups)

        with caplog.at_level("WARNING"):
            delivery.compensate(_lost(_bound_for(hub, value=5)))

        assert "lost close of m in scene s1" in caplog.text

    def test_evicted_row_selection_clears_pending_slot(self) -> None:
        # An evicted row_selection_changed leaves the optimistic pending selection
        # rendering forever (the Hub, never told, holds the pre-gesture set and a
        # grow-from-empty pick never converges). The eviction must clear it.
        ws = WidgetState(TableStates())
        ws.set(f"t{WidgetState.ROW_SELECTION_PENDING_SUFFIX}", frozenset({"A"}))
        ws.set(f"t{WidgetState.ROW_SELECTION_HONOURED_SUFFIX}", frozenset())
        delivery = _compensator(widget_state=ws)

        delivery.compensate(_lost(_evicted("row_selection_changed", "t")))

        assert ws.get(f"t{WidgetState.ROW_SELECTION_PENDING_SUFFIX}") is None
        assert ws.get(f"t{WidgetState.ROW_SELECTION_HONOURED_SUFFIX}") is None

    def test_evicted_header_toggle_clears_the_pending_open_state(self) -> None:
        # The arbiter's pending slot outvotes the Hub flag for as long as it is
        # held, and only a Hub-driven operation clears it — which an evicted
        # toggle guarantees will never come. Without this the header renders the
        # user's optimistic open state against a Hub that never agreed.
        ws = WidgetState(TableStates())
        ws.set(f"h{WidgetState.HEADER_OPEN_PENDING_SUFFIX}", True)
        delivery = _compensator(widget_state=ws)

        delivery.compensate(_lost(_evicted("header_toggled", "h")))

        assert ws.get(f"h{WidgetState.HEADER_OPEN_PENDING_SUFFIX}") is None

    def test_evicted_tab_change_clears_both_selection_slots(self) -> None:
        # The pending slot suppresses a re-fire and the honoured slot suppresses
        # the force-select that would pull the bar back, so an evicted TabChanged
        # strands the display on a tab the Hub never selected. Clearing both lets
        # the next frame force-select the Hub's active tab — without firing, since
        # an unhonoured slot reads as no user switch.
        ws = WidgetState(TableStates())
        ws.set(f"tb{WidgetState.PENDING_SUFFIX}", "two")
        ws.set(f"tb{WidgetState.HONOURED_SUFFIX}", "one")
        delivery = _compensator(widget_state=ws)

        delivery.compensate(_lost(_evicted("tab_changed", "tb")))

        assert ws.get(f"tb{WidgetState.PENDING_SUFFIX}") is None
        assert ws.get(f"tb{WidgetState.HONOURED_SUFFIX}") is None

    def test_evicted_value_commit_clears_the_optimistic_echo(self) -> None:
        # The continuous-edit arbiter honours a committed value until the Hub
        # value moves off the one observed at commit time. An evicted commit means
        # it never will, so the committed value would render forever.
        ws = WidgetState(TableStates())
        ws.set(f"i{WidgetState.CONTINUOUS_EDIT_COMMITTED_SUFFIX}", "typed")
        ws.set(f"i{WidgetState.CONTINUOUS_EDIT_COMMIT_HUB_SUFFIX}", "old")
        delivery = _compensator(widget_state=ws)

        delivery.compensate(_lost(_evicted("value_changed", "i")))

        assert ws.get(f"i{WidgetState.CONTINUOUS_EDIT_COMMITTED_SUFFIX}") is None
        assert ws.get(f"i{WidgetState.CONTINUOUS_EDIT_COMMIT_HUB_SUFFIX}") is None

    def test_a_lost_commit_leaves_a_live_edit_alone(self) -> None:
        # The buffer is the user's keystrokes, not optimism about the Hub: a
        # commit lost in flight must not wipe what is being typed now.
        ws = WidgetState(TableStates())
        ws.set(f"i{WidgetState.CONTINUOUS_EDIT_BUFFER_SUFFIX}", "still typing")
        ws.set(f"i{WidgetState.CONTINUOUS_EDIT_EDITING_SUFFIX}", True)
        delivery = _compensator(widget_state=ws)

        delivery.compensate(_lost(_evicted("value_changed", "i")))

        assert ws.get(f"i{WidgetState.CONTINUOUS_EDIT_BUFFER_SUFFIX}") == "still typing"
        assert ws.get(f"i{WidgetState.CONTINUOUS_EDIT_EDITING_SUFFIX}") is True

    def test_a_lost_click_leaves_another_elements_closing_popup_alone(self) -> None:
        # A click's whole effect is Hub-side, so its eviction owes the display
        # nothing — and must not reach for a neighbouring popup's dismissal.
        popups = PopupLedger()
        slot = popups.slot(HubScopedKey(HubId("hub.example.com", 1), "s1"), "m")
        slot.close()
        delivery = _compensator(popups=popups)
        click = RemoteEventHandlerInvocation(
            element_id="b", action="click", scene_id="s1", ts=1.0
        )

        delivery.compensate(_lost(click))

        assert slot.state is PopupState.CLOSING

    def test_scene_less_event_is_ignored(self) -> None:
        delivery = _compensator(widget_state=None)
        # No scene_id → no widget state to revert; must not raise.
        delivery.compensate(_lost(_evicted("modal_closed", "m", scene_id=None)))


class TestSupersededEvictionRevertsNothing:
    """A live gesture keeps its latch when an older one of its kind ages out.

    The user interacts twice in quick succession and the first interaction ages
    out while the second is still in flight. Compensating the older one would
    snap the widget back to the Hub's value with a live interaction still
    awaiting its answer -- the double-step, arriving by a second route. The
    latch stands until the newer gesture is answered or is itself lost.
    """

    def test_a_superseded_header_toggle_leaves_the_pending_open_state(self) -> None:
        ws = WidgetState(TableStates())
        ws.set(f"h{WidgetState.HEADER_OPEN_PENDING_SUFFIX}", True)
        delivery = _compensator(widget_state=ws)
        evicted, _buf = _aged_out_while_newer_held("header_toggled", "h")

        delivery.compensate(evicted)

        assert ws.get(f"h{WidgetState.HEADER_OPEN_PENDING_SUFFIX}") is True

    def test_a_superseded_tab_change_leaves_both_selection_slots(self) -> None:
        ws = WidgetState(TableStates())
        ws.set(f"tb{WidgetState.PENDING_SUFFIX}", "three")
        ws.set(f"tb{WidgetState.HONOURED_SUFFIX}", "two")
        delivery = _compensator(widget_state=ws)
        evicted, _buf = _aged_out_while_newer_held("tab_changed", "tb")

        delivery.compensate(evicted)

        assert ws.get(f"tb{WidgetState.PENDING_SUFFIX}") == "three"
        assert ws.get(f"tb{WidgetState.HONOURED_SUFFIX}") == "two"

    def test_a_superseded_value_commit_leaves_the_committed_echo(self) -> None:
        ws = WidgetState(TableStates())
        ws.set(f"i{WidgetState.CONTINUOUS_EDIT_COMMITTED_SUFFIX}", "second")
        ws.set(f"i{WidgetState.CONTINUOUS_EDIT_COMMIT_HUB_SUFFIX}", "old")
        delivery = _compensator(widget_state=ws)
        evicted, _buf = _aged_out_while_newer_held("value_changed", "i")

        delivery.compensate(evicted)

        assert ws.get(f"i{WidgetState.CONTINUOUS_EDIT_COMMITTED_SUFFIX}") == "second"
        assert ws.get(f"i{WidgetState.CONTINUOUS_EDIT_COMMIT_HUB_SUFFIX}") == "old"

    def test_the_newer_gesture_still_compensates_when_it_is_lost_in_turn(self) -> None:
        # The latch is not stranded: once the surviving toggle ages out too,
        # nothing is left speaking for the header and the slot is handed back.
        ws = WidgetState(TableStates())
        ws.set(f"h{WidgetState.HEADER_OPEN_PENDING_SUFFIX}", True)
        delivery = _compensator(widget_state=ws)
        first, buf = _aged_out_while_newer_held("header_toggled", "h")
        delivery.compensate(first)

        delivery.compensate(buf.expire(now=110.0))

        assert ws.get(f"h{WidgetState.HEADER_OPEN_PENDING_SUFFIX}") is None

    def test_the_newer_gesture_delivered_leaves_the_latch_for_its_answer(self) -> None:
        # Delivery drains the buffer between the eviction and the compensation,
        # so the split must already be taken: the sent toggle is no longer held
        # while its answer is still outstanding, and the latch must survive.
        ws = WidgetState(TableStates())
        ws.set(f"h{WidgetState.HEADER_OPEN_PENDING_SUFFIX}", True)
        delivery, handoff = _build()
        compensator = _compensator(widget_state=ws)
        evicted, buf = _aged_out_while_newer_held("header_toggled", "h")
        offers = _flush(delivery, buf, handoff, now=104.0)
        _report(delivery, buf, offers, "sent", now=104.0)
        assert buf.is_empty  # the surviving toggle went to the Hub this frame

        compensator.compensate(evicted)

        assert ws.get(f"h{WidgetState.HEADER_OPEN_PENDING_SUFFIX}") is True


def _node_toggled(node_id: str) -> RemoteEventHandlerInvocation:
    return _evicted("node_toggled", "tree", value={"node_id": node_id, "open": True})


class TestBranchHolds:
    """A tree branch's hold ends on the push after its send, or on its loss."""

    def test_a_toggle_still_buffered_keeps_its_hold_through_a_push(self) -> None:
        ws = WidgetState(TableStates())
        pending = NodeOpenPending(ws, "tree")
        pending.hold("a", is_open=True)

        ws.reset_session_slots()

        assert pending.confirm("a", authoritative=False) is True

    def test_two_branches_evicted_together_both_give_their_holds_up(self) -> None:
        ws = WidgetState(TableStates())
        pending = NodeOpenPending(ws, "tree")
        for node in ("a", "b"):
            pending.hold(node, is_open=True)
        buf = PendingInteractions(max_age=3.0, max_count=128)
        buf.admit([_node_toggled("a"), _node_toggled("b")], now=100.0)

        _compensator(widget_state=ws).compensate(buf.expire(now=104.0))

        assert pending.confirm("a", authoritative=False) is False
        assert pending.confirm("b", authoritative=False) is False

    def test_a_branch_lost_while_another_is_in_flight_gives_its_hold_up(self) -> None:
        ws = WidgetState(TableStates())
        pending = NodeOpenPending(ws, "tree")
        for node in ("a", "b"):
            pending.hold(node, is_open=True)
        buf = PendingInteractions(max_age=3.0, max_count=128)
        buf.admit([_node_toggled("a")], now=100.0)
        buf.admit([_node_toggled("b")], now=103.5)

        _compensator(widget_state=ws).compensate(buf.expire(now=104.0))

        assert pending.confirm("a", authoritative=False) is False
        assert pending.confirm("b", authoritative=False) is True

    def test_a_superseded_toggle_leaving_the_buffer_does_not_strand_the_hold(
        self,
    ) -> None:
        ws = WidgetState(TableStates())
        pending = NodeOpenPending(ws, "tree")
        pending.hold("a", is_open=False)
        pending.hold("a", is_open=True)
        buf = PendingInteractions(max_age=3.0, max_count=128)
        buf.admit([_node_toggled("a")], now=100.0)
        buf.admit([_node_toggled("a")], now=103.5)
        comp = _compensator(widget_state=ws)

        comp.compensate(buf.expire(now=104.0))  # the older one ages out, superseded
        scenes = MagicMock()
        scenes.widget_state_for.return_value = ws
        delivery, handoff = _build(scenes=scenes)
        offers = _flush(delivery, buf, handoff, now=104.0)
        _report(delivery, buf, offers, "sent", now=104.0)
        ws.reset_session_slots()

        assert pending.confirm("a", authoritative=False) is False  # not stranded


class TestRevertLogging:
    def test_an_eviction_after_the_backstop_does_not_log_a_clearing_twice(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        ws = WidgetState(TableStates())
        pending = NodeOpenPending(ws, "tree")
        pending.hold("a", is_open=True)
        pending.release("a")  # the backstop already ended it
        buf = PendingInteractions(max_age=3.0, max_count=128)
        buf.admit([_node_toggled("a")], now=100.0)

        with caplog.at_level("WARNING"):
            _compensator(widget_state=ws).compensate(buf.expire(now=104.0))

        assert "cleared a tree's pending toggle" not in caplog.text

    def test_an_eviction_of_a_held_toggle_logs_one_clearing(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        ws = WidgetState(TableStates())
        NodeOpenPending(ws, "tree").hold("a", is_open=True)
        buf = PendingInteractions(max_age=3.0, max_count=128)
        buf.admit([_node_toggled("a")], now=100.0)

        with caplog.at_level("WARNING"):
            _compensator(widget_state=ws).compensate(buf.expire(now=104.0))

        assert caplog.text.count("cleared a tree's pending toggle") == 1


class TestDeliveryNeverRaisesOnToggles:
    def test_a_toggle_with_a_malformed_value_is_still_reported_sent(self) -> None:
        scenes = MagicMock()
        scenes.widget_state_for.return_value = WidgetState(TableStates())
        delivery, handoff = _build(scenes=scenes)
        pending = PendingInteractions()
        pending.admit(
            [_evicted("node_toggled", "tree", value={"open": True})], now=100.0
        )
        offers = _flush(delivery, pending, handoff)

        evicted = _report(delivery, pending, offers, "sent")

        assert (pending.is_empty, evicted.lost) == (True, ())
