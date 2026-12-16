"""Unit tests for InteractionDelivery — the display's outbound interaction leg.

Cover the two delivery routes (scene owner, declared Hub) and the undeliverable
case -- there is no broadcast fallback -- plus the eviction compensation for
every interaction kind that latches display-side state, driving the
collaborator directly with lightweight stand-ins for the socket server and
scene widget state.
"""

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

from punt_lux.display.evictions import Evictions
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


def _build(
    *,
    fd_to_client: dict[int, object] | None = None,
    scene_to_owner: dict[str, int] | None = None,
    hub_fds: dict[str, int] | None = None,
    send_results: dict[object, bool] | None = None,
    scenes: MagicMock | None = None,
) -> tuple[InteractionDelivery, MagicMock]:
    socket_listener = MagicMock()
    socket_listener.fd_to_client = fd_to_client or {}
    socket_listener.fd_for_hub_token.side_effect = (hub_fds or {}).get
    results = send_results or {}

    def _send(sock: object, _msg: object) -> bool:
        return results.get(sock, True)

    socket_listener.sender.send_to_client.side_effect = _send
    scenes = scenes if scenes is not None else MagicMock()
    scenes.scene_to_owner = scene_to_owner or {}
    delivery = InteractionDelivery(
        socket_listener=socket_listener,
        sender=socket_listener.sender,
        scenes=scenes,
    )
    return delivery, socket_listener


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


class TestDeliver:
    def test_routes_to_the_hub_the_scene_event_names(self) -> None:
        owner_sock = object()
        delivery, socket_listener = _build(
            fd_to_client={7: owner_sock}, hub_fds={"hub-a": 7}
        )
        event = RemoteEventHandlerInvocation(
            element_id="b", action="click", scene_id="s1", ts=1.0, hub_token="hub-a"
        )

        assert delivery.deliver([event]) == ((event,), ())  # delivered, none dropped
        socket_listener.sender.send_to_client.assert_called_once_with(owner_sock, event)

    def test_a_sent_toggle_gives_its_hold_up_to_the_next_push(self) -> None:
        owner_sock = object()
        ws = WidgetState(TableStates())
        scenes = MagicMock()
        scenes.widget_state_for.return_value = ws
        delivery, _ = _build(
            fd_to_client={7: owner_sock}, hub_fds={"hub-a": 7}, scenes=scenes
        )
        pending = NodeOpenPending(ws, "tree")
        pending.hold("a", is_open=True)

        delivery.deliver([_node_toggled("a")])
        ws.reset_session_slots()

        assert pending.confirm("a", authoritative=False) is False

    def test_a_blocked_toggle_keeps_its_hold_through_a_push(self) -> None:
        owner_sock = object()
        ws = WidgetState(TableStates())
        scenes = MagicMock()
        scenes.widget_state_for.return_value = ws
        delivery, _ = _build(
            fd_to_client={7: owner_sock},
            hub_fds={"hub-a": 7},
            send_results={owner_sock: False},
            scenes=scenes,
        )
        pending = NodeOpenPending(ws, "tree")
        pending.hold("a", is_open=True)

        delivery.deliver([_node_toggled("a")])
        ws.reset_session_slots()

        assert pending.confirm("a", authoritative=False) is True

    def test_routes_a_scene_less_event_to_its_declared_hub(self) -> None:
        # A menu-sourced event carries no scene -- it carries the HubId its
        # menu was replicated from instead, so delivery names that one Hub's
        # connection rather than guessing.
        hub_sock = object()
        delivery, socket_listener = _build(
            fd_to_client={9: hub_sock}, hub_fds={"hub-a": 9}
        )
        event = RemoteEventHandlerInvocation(
            element_id="m", action="menu", ts=1.0, hub_token="hub-a"
        )

        assert delivery.deliver([event]) == ((event,), ())
        socket_listener.sender.send_to_client.assert_called_once_with(hub_sock, event)

    def test_a_popup_close_whose_hub_is_reconnecting_is_held_not_dropped(self) -> None:
        sock = object()
        hub_fds: dict[str, int] = {}
        delivery, listener = _build(fd_to_client={9: sock})
        listener.fd_for_hub_token.side_effect = hub_fds.get
        event = RemoteEventHandlerInvocation(
            element_id="m",
            action="changed",
            event_kind="modal_closed",
            scene_id="s1",
            ts=1.0,
            value=1,
            hub_token="hub-b",
        )

        assert delivery.deliver([event]) == ((), ())  # held for the reconnect

        hub_fds["hub-b"] = 9
        assert delivery.deliver([event]) == ((event,), ())

    def test_a_popup_close_reaches_only_the_hub_it_names(self) -> None:
        # Two Hubs hold scene "s1"; the flattened scene-owner map points at Hub A.
        # The close names Hub B by token, so only B's connection may receive it.
        a_sock, b_sock = object(), object()
        delivery, socket_listener = _build(
            fd_to_client={7: a_sock, 8: b_sock},
            scene_to_owner={"s1": 7},
            hub_fds={"hub-a": 7, "hub-b": 8},
        )
        event = RemoteEventHandlerInvocation(
            element_id="m",
            action="changed",
            event_kind="modal_closed",
            scene_id="s1",
            ts=1.0,
            value=1,
            hub_token="hub-b",
        )

        assert delivery.deliver([event]) == ((event,), ())
        socket_listener.sender.send_to_client.assert_called_once_with(b_sock, event)

    def test_a_menu_click_never_reaches_a_second_live_hub(self) -> None:
        # Two Hubs connected; a click declaring hub-a's token must resolve to
        # hub-a's own connection only -- the misrouting a broadcast risked.
        a_sock, b_sock = object(), object()
        delivery, socket_listener = _build(
            fd_to_client={9: a_sock, 10: b_sock}, hub_fds={"hub-a": 9, "hub-b": 10}
        )
        event = RemoteEventHandlerInvocation(
            element_id="m", action="menu", ts=1.0, hub_token="hub-a"
        )

        delivery.deliver([event])

        sent_to = [
            c.args[0] for c in socket_listener.sender.send_to_client.call_args_list
        ]
        assert sent_to == [a_sock]  # exactly hub-a's socket, never hub-b's

    def test_a_frame_end_reaches_only_the_hub_of_the_clicked_frame(self) -> None:
        # Two Hubs show the same local scene id, so the flattened scene map sends it
        # to whichever Hub was recorded last (hub-b, fd 10). The close names its own
        # Hub by token, and that, not the scene id, decides where it goes.
        a_sock, b_sock = object(), object()
        delivery, socket_listener = _build(
            fd_to_client={9: a_sock, 10: b_sock},
            scene_to_owner={"s1": 10},
            hub_fds={"hub-a": 9, "hub-b": 10},
        )
        event = RemoteEventHandlerInvocation(
            element_id="board",
            action="frame_end",
            event_kind="frame_end",
            ts=1.0,
            scene_id="s1",
            hub_token="hub-a",
        )

        delivery.deliver([event])

        sent_to = [
            c.args[0] for c in socket_listener.sender.send_to_client.call_args_list
        ]
        assert sent_to == [a_sock]

    def test_a_scene_less_hub_less_event_is_dropped_not_held(self) -> None:
        # No scene, no declared Hub: unroutable now and forever, so dropped --
        # removed and compensated at once, never left stuck in the buffer.
        delivery, socket_listener = _build()
        event = RemoteEventHandlerInvocation(element_id="b", action="click", ts=1.0)

        assert delivery.deliver([event]) == ((event,), (event,))  # removed, dropped
        socket_listener.sender.send_to_client.assert_not_called()

    def test_an_unresolvable_hub_token_is_deferred_not_dropped(self) -> None:
        # The declared Hub is absent this instant -- perhaps mid-reconnect -- so
        # the click is deferred: neither sent nor dropped, and kept in the buffer
        # (removed is empty) so a reconnect within the window can still deliver it.
        delivery, socket_listener = _build()
        event = RemoteEventHandlerInvocation(
            element_id="m", action="menu", ts=1.0, hub_token="absent-hub"
        )

        assert delivery.deliver([event]) == ((), ())  # kept, not dropped
        socket_listener.sender.send_to_client.assert_not_called()

    def test_a_deferred_event_does_not_stall_a_later_deliverable_one(self) -> None:
        """A menu click whose Hub is absent is held (deferred), yet must not
        stall a deliverable click behind it: the deliverable one still goes."""
        good_sock = object()
        delivery, socket_listener = _build(
            fd_to_client={9: good_sock}, hub_fds={"hub-a": 9}
        )
        deferred = RemoteEventHandlerInvocation(
            element_id="m1", action="menu", ts=1.0, hub_token="absent-hub"
        )
        deliverable = RemoteEventHandlerInvocation(
            element_id="m2", action="menu", ts=1.0, hub_token="hub-a"
        )

        removed, dropped = delivery.deliver([deferred, deliverable])

        assert removed == (deliverable,)  # only the deliverable one leaves the buffer
        assert dropped == ()  # the deferred one is neither sent nor dropped -- held
        socket_listener.sender.send_to_client.assert_called_once_with(
            good_sock, deliverable
        )

    def test_delivery_stops_at_first_unsent_event(self) -> None:
        # A failed send ends the frame: that event and every one after it stay
        # unsent (removed is empty -- delivery stopped at the block), in order.
        dead = object()
        delivery, _ = _build(
            fd_to_client={9: dead}, hub_fds={"hub-a": 9}, send_results={dead: False}
        )
        first = RemoteEventHandlerInvocation(
            element_id="a", action="click", ts=1.0, hub_token="hub-a"
        )
        second = RemoteEventHandlerInvocation(
            element_id="b", action="click", ts=1.0, hub_token="hub-a"
        )

        assert delivery.deliver([first, second]) == ((), ())  # none landed

    def test_delivered_prefix_leaves_the_buffer_before_a_stop(self) -> None:
        good, bad = object(), object()
        delivery, _ = _build(
            fd_to_client={8: good, 9: bad},
            hub_fds={"hub-a": 8, "hub-b": 9},
            send_results={bad: False},
        )
        # first routes to `good` via its declared Hub (delivered); second
        # targets the dead scene owner and blocks the line.
        first = RemoteEventHandlerInvocation(
            element_id="a", action="click", ts=1.0, hub_token="hub-a"
        )
        second = RemoteEventHandlerInvocation(
            element_id="b", action="click", scene_id="s9", ts=1.0, hub_token="hub-b"
        )

        assert delivery.deliver([first, second]) == ((first,), ())  # only the prefix

    def test_a_scene_event_that_names_no_hub_is_dropped(self) -> None:
        owner_sock = object()
        delivery, socket_listener = _build(
            fd_to_client={7: owner_sock},
            scene_to_owner={"s1": 7},
            hub_fds={"hub-a": 7},
        )
        event = RemoteEventHandlerInvocation(
            element_id="b", action="click", scene_id="s1", ts=1.0
        )

        assert delivery.deliver([event]) == (
            (event,),
            (event,),
        )  # the scene map is no route
        socket_listener.sender.send_to_client.assert_not_called()

    def test_missing_owner_socket_stops_delivery(self) -> None:
        delivery, socket_listener = _build(hub_fds={"hub-a": 7})  # fd 7 not mapped
        event = RemoteEventHandlerInvocation(
            element_id="b", action="click", scene_id="s1", ts=1.0, hub_token="hub-a"
        )

        assert delivery.deliver([event]) == ((), ())
        socket_listener.sender.send_to_client.assert_not_called()

    def test_spent_budget_delivers_nothing(self) -> None:
        # When the frame budget is spent, ``SocketListener.send_to_client`` returns
        # False (its deadline has passed). Delivery stops at the first refusal so
        # the caller re-holds the whole prefix for the next frame.
        sock = object()
        delivery, socket_listener = _build(
            fd_to_client={9: sock}, hub_fds={"hub-a": 9}, send_results={sock: False}
        )
        event = RemoteEventHandlerInvocation(
            element_id="b", action="click", ts=1.0, hub_token="hub-a"
        )

        assert delivery.deliver([event]) == ((), ())
        assert socket_listener.sender.send_to_client.call_count == 1

    def test_a_menu_click_survives_its_hubs_reconnect(self) -> None:
        # The Hub is absent at the first flush -- the click is deferred and kept,
        # not dropped -- then it reconnects and the held click is delivered. This
        # is the reconnect-window case the deferral exists to close.
        hub_sock = object()
        delivery, socket_listener = _build()  # no Hubs connected yet
        buf = PendingInteractions()
        event = RemoteEventHandlerInvocation(
            element_id="m", action="menu", ts=1.0, hub_token="hub-a"
        )
        buf.admit([event], now=100.0)

        removed, dropped = delivery.deliver(buf.pending_events())
        buf.discard_delivered(removed)
        assert (removed, dropped) == ((), ())  # deferred: neither sent nor dropped
        assert [e.element_id for e in buf.pending_events()] == ["m"]  # still held

        socket_listener.fd_to_client[9] = hub_sock  # hub-a reconnects
        socket_listener.fd_for_hub_token.side_effect = {"hub-a": 9}.get

        removed, dropped = delivery.deliver(buf.pending_events())
        buf.discard_delivered(removed)
        assert removed == (event,)
        assert buf.is_empty  # delivered on reconnect, no longer held
        socket_listener.sender.send_to_client.assert_called_once_with(hub_sock, event)

    def test_a_deferred_menu_click_ages_out_when_its_hub_never_returns(self) -> None:
        # A truly-departed Hub's click is held only for the bounded window; once
        # it ages out the buffer gives it up. A menu click latches nothing, so
        # compensating the aged-out click is a harmless no-op (it must not raise).
        delivery, socket_listener = _build()  # Hub never present
        buf = PendingInteractions(max_age=3.0)
        event = RemoteEventHandlerInvocation(
            element_id="m", action="menu", ts=1.0, hub_token="gone-hub"
        )
        buf.admit([event], now=100.0)
        removed, _dropped = delivery.deliver(buf.pending_events())
        buf.discard_delivered(removed)
        assert [e.element_id for e in buf.pending_events()] == ["m"]  # held at first

        _compensator().compensate(buf.expire(now=104.0))  # past max_age

        assert buf.is_empty  # aged out once the reconnect window lapsed
        socket_listener.sender.send_to_client.assert_not_called()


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
        owner_sock = object()
        delivery, _ = _build(fd_to_client={7: owner_sock}, hub_fds={"hub-a": 7})
        compensator = _compensator(widget_state=ws)
        evicted, buf = _aged_out_while_newer_held("header_toggled", "h")
        removed, _dropped = delivery.deliver(buf.pending_events())
        buf.discard_delivered(removed)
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
        delivery, _ = _build(
            fd_to_client={7: object()}, hub_fds={"hub-a": 7}, scenes=scenes
        )
        delivery.deliver(buf.pending_events())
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
        owner_sock = object()
        scenes = MagicMock()
        scenes.widget_state_for.return_value = WidgetState(TableStates())
        delivery, _ = _build(
            fd_to_client={7: owner_sock}, hub_fds={"hub-a": 7}, scenes=scenes
        )
        event = _evicted("node_toggled", "tree", value={"open": True})

        removed, dropped = delivery.deliver([event])

        assert removed == (event,)
        assert dropped == ()
