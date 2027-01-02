"""The form recipe's per-form Submit topic against the real Hub and session inbox.

``plugin/skills/scene-form/SKILL.md`` has the agent subscribe to
``form.submit.<random>``, check each received event's topic and payload against
its own form, and unsubscribe when the form is over. These tests drive that
recipe through ``PubSubOperations`` and show that a click left over from form A
cannot complete form B, while the old shared topic let it.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Self, cast, final

import pytest

from punt_lux.hub import hub, hub_display, hub_lifecycle
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.inbox import (
    bind_inbox,
    ensure_writer,
    inbox_depth_for,
)
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.display_port import DisplayPort
from punt_lux.operations.ports import HubPorts
from punt_lux.operations.pubsub import PubSubOperations
from punt_lux.operations.room_requests import RoomAccess
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.button import ButtonElement
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations import OpError, PublishRequest
from punt_lux.wire.operations.pubsub import BusEvent, Received
from punt_lux.wire.operations.pubsub_acks import Published
from punt_lux.wire.operations.recv_wait import RecvWait
from tests.placed_caller import placed_caller

_OLD_TOPIC = "form.submit"


@final
class _Form:
    """One form instance as the skill describes it: a topic, a scene, a button."""

    _ops: PubSubOperations
    _scope: Scope
    _topic: str
    _scene_id: str
    __slots__ = ("_ops", "_scene_id", "_scope", "_topic")

    def __new__(
        cls, ops: PubSubOperations, scope: Scope, topic: str, scene_id: str
    ) -> Self:
        self = super().__new__(cls)
        self._ops = ops
        self._scope = scope
        self._topic = topic
        self._scene_id = scene_id
        return self

    def subscribe(self) -> None:
        result = self._ops.subscribe(self._topic, scope=self._scope)
        assert not isinstance(result, OpError), result

    def unsubscribe(self) -> None:
        self._ops.unsubscribe(self._topic, scope=self._scope)

    def click_submit(self) -> int:
        """Publish what the Submit button's ``publish`` mapping declares."""
        payload: dict[str, object] = {
            "scene_id": self._scene_id,
            "element_id": "submit",
        }
        result = self._ops.publish(
            self._topic, PublishRequest(payload=payload), scope=self._scope
        )
        assert isinstance(result, Published)
        return result.delivered

    def is_my_submit(self, event: BusEvent) -> bool:
        """The skill's receive check: this form's topic, scene and button."""
        return (
            event.topic == self._topic
            and event.payload.get("scene_id") == self._scene_id
            and event.payload.get("element_id") == "submit"
        )

    def wait_for_submit(self) -> int:
        """Receive until this form's Submit; return how many events were ignored."""
        ignored = 0
        while True:
            result = asyncio.run(
                self._ops.receive(scope=self._scope, wait=RecvWait(0.0))
            )
            assert not isinstance(result, OpError)
            assert isinstance(result, Received)
            if result.event is None:
                msg = "no Submit for this form was queued"
                raise AssertionError(msg)
            if self.is_my_submit(result.event):
                return ignored
            ignored += 1


@pytest.fixture
def scope() -> Iterator[Scope]:
    connection = ConnectionId("anchor-form-topics")
    with placed_caller(str(connection)):
        caller = Scope.in_process(connection)
        scene = SceneId(ConnectionScopedId.compose(connection, "settings-form"))
        hub_display.show_scene(
            caller,
            scene,
            [ButtonElement(id="submit", label="Submit")],
            ScenePresentation(scene),
        )
        try:
            yield caller
        finally:
            hub_display.frames.remove_frame(scene)


def _ops(scope: Scope) -> PubSubOperations:
    ensure_writer(scope.connection_id, scope.client_host)
    ports = HubPorts(
        element_factory=hub_element_factory,
        ensure_writer=ensure_writer,
        bind_inbox=bind_inbox,
        inbox_depth=inbox_depth_for,
        display_port=cast("DisplayPort", object()),
    )
    rooms = RoomAccess(hub_display, hub_display.rooms)
    return PubSubOperations(hub, hub_lifecycle, ports, rooms)


def test_an_extra_click_on_form_a_cannot_complete_form_b(scope: Scope) -> None:
    ops = _ops(scope)
    form_a = _Form(ops, scope, "form.submit.aaaa1111", "settings-form")
    form_a.subscribe()
    form_a.click_submit()
    form_a.click_submit()  # a double click: the second stays queued
    assert form_a.wait_for_submit() == 0
    form_a.unsubscribe()

    form_b = _Form(ops, scope, "form.submit.bbbb2222", "settings-form")
    form_b.subscribe()
    form_b.click_submit()

    # Form B skips A's leftover click and completes on its own.
    assert form_b.wait_for_submit() == 1


def test_a_click_after_unsubscribing_reaches_no_subscription(scope: Scope) -> None:
    form = _Form(_ops(scope), scope, "form.submit.cccc3333", "settings-form")
    form.subscribe()
    form.unsubscribe()

    assert form.click_submit() == 0


def test_the_shared_topic_let_form_a_complete_form_b(scope: Scope) -> None:
    ops = _ops(scope)
    form_a = _Form(ops, scope, _OLD_TOPIC, "settings-form")
    form_a.subscribe()
    form_a.click_submit()
    form_a.click_submit()
    form_a.wait_for_submit()

    form_b = _Form(ops, scope, _OLD_TOPIC, "settings-form")

    # No click on form B yet, and its wait still returns: A's stale click.
    assert form_b.wait_for_submit() == 0
