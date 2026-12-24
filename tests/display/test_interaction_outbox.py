"""The outbox stamps, queues, holds and offers the Display's interactions."""

from __future__ import annotations

from typing import Any

from punt_lux.display.handoff import Handoff
from punt_lux.display.interaction_delivery import InteractionDelivery
from punt_lux.display.interaction_outbox import InteractionOutbox
from punt_lux.display.pending_interactions import PendingInteractions
from punt_lux.display.replica import PopupLedger, SceneReplica
from punt_lux.display.replica.retired_elements import RetiredElements
from punt_lux.wire.model import RemoteEventHandlerInvocation
from punt_lux.wire.model.identity import HubId, HubScopedKey

_HUB = HubId.stub()
_SCENE = HubScopedKey(_HUB, "main")


def _click(element_id: str = "b1") -> RemoteEventHandlerInvocation:
    return RemoteEventHandlerInvocation(element_id=element_id, action="click", ts=1.0)


def _outbox() -> tuple[InteractionOutbox, PendingInteractions, list[dict[str, Any]]]:
    scenes = SceneReplica(popups=PopupLedger(), on_scene_replaced=lambda _r: None)
    pending = PendingInteractions()
    log: list[dict[str, Any]] = []
    outbox = InteractionOutbox(
        pending=pending,
        delivery=InteractionDelivery(handoff=Handoff.detached(), scenes=scenes),
        scenes=scenes,
        record_event=log.append,
    )
    return outbox, pending, log


def _queued(outbox: InteractionOutbox) -> list[RemoteEventHandlerInvocation]:
    return list(outbox._queue)


class TestEmit:
    def test_outside_any_scene_the_event_is_queued_unstamped(self) -> None:
        outbox, _, _ = _outbox()
        outbox.emit(_click())
        assert [e.hub_token for e in _queued(outbox)] == [None]

    def test_the_painting_scene_stamps_hub_and_scene(self) -> None:
        outbox, _, _ = _outbox()
        outbox.painting(_SCENE)
        outbox.emit(_click())
        (event,) = _queued(outbox)
        assert (event.hub_token, event.scene_id) == (_HUB.wire_token, "main")

    def test_an_event_with_a_hub_token_keeps_it(self) -> None:
        outbox, _, _ = _outbox()
        outbox.painting(_SCENE)
        menu = RemoteEventHandlerInvocation(
            element_id="m", action="click", ts=1.0, hub_token="other"
        )
        outbox.emit(menu)
        assert _queued(outbox) == [menu]


class TestStampingAs:
    def test_events_inside_the_block_name_its_scene(self) -> None:
        outbox, _, _ = _outbox()
        with outbox.stamping_as(_SCENE):
            outbox.emit(_click())
        assert _queued(outbox)[0].scene_id == "main"

    def test_the_prior_scene_returns_after_the_block(self) -> None:
        outbox, _, _ = _outbox()
        other = HubScopedKey(_HUB, "side")
        outbox.painting(other)
        with outbox.stamping_as(_SCENE):
            pass
        outbox.emit(_click())
        assert _queued(outbox)[0].scene_id == "side"

    def test_the_prior_scene_returns_when_the_block_raises(self) -> None:
        outbox, _, _ = _outbox()
        try:
            with outbox.stamping_as(_SCENE):
                raise RuntimeError("boom")
        except RuntimeError:
            pass
        outbox.emit(_click())
        assert _queued(outbox)[0].hub_token is None


class TestFlush:
    def test_flush_moves_the_queue_into_the_hold_and_logs_it(self) -> None:
        outbox, pending, log = _outbox()
        outbox.emit(_click())
        outbox.flush()
        assert _queued(outbox) == []
        assert not pending.is_empty
        assert [entry["element_id"] for entry in log] == ["b1"]

    def test_flush_with_nothing_to_do_logs_nothing(self) -> None:
        outbox, pending, log = _outbox()
        outbox.flush()
        assert pending.is_empty
        assert log == []


class TestDrainElements:
    def test_a_retired_element_loses_its_queued_and_held_interactions(self) -> None:
        outbox, pending, _ = _outbox()
        outbox.painting(_SCENE)
        pending.admit([outbox._delivery.stamped(_click("gone"), _SCENE)], now=100.0)
        outbox.emit(_click("gone"))
        outbox.emit(_click("kept"))

        outbox.drain_elements(RetiredElements(_SCENE, frozenset({"gone"}), "replaced"))

        assert [e.element_id for e in _queued(outbox)] == ["kept"]
        assert pending.is_empty
