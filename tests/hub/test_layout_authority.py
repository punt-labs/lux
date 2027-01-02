"""Authority belongs to one confirmed layout on the current Display connection."""

from __future__ import annotations

from typing import TYPE_CHECKING

import punt_lux.hub as hub
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_interaction_dispatch import HubInteractionDispatch
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.scope import Scope
from tests.rest._fakes import DEFAULT_CONNECTION, make_client

if TYPE_CHECKING:
    import pytest


def test_no_authority_before_confirmation_or_after_layout_collision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    client = make_client(factory=store)
    assert client.put(
        "/scenes/w",
        json={
            "scene_id": "w",
            "elements": [{"kind": "text", "id": "a", "content": "writer"}],
        },
    ).is_success
    (sid,) = store.display.live_scene_ids()
    rooms = store.display.rooms
    monkeypatch.setattr(hub, "hub_display", store.display)
    scope = Scope.in_process(DEFAULT_CONNECTION)
    layout = "a" * 32
    blue = "b" * 32
    second = "c" * 32
    rooms.connected("dial-one")

    def send(serial: int, ident: str, dial: str = "dial-one") -> bool:
        decision = RoomPlacement(
            generation=store.display.frames.generation_of(sid),
            room=blue,
            serial=serial,
            layout_id=ident,
            minimized=False,
            user_placed=True,
        )
        return rooms.receive(sid, sid, decision, received_on=dial)

    assert not send(1, "")
    assert rooms.room_for(scope) is None and rooms.layout_for(scope) is None
    assert send(2, layout)
    assert rooms.room_for(scope) == blue and rooms.layout_for(scope) == layout
    revision = rooms.revision_for(scope)
    assert not send(3, second)
    assert rooms.room_for(scope) is None and rooms.frame_room(sid) is None
    assert not send(4, layout)
    rooms.connected("dial-two")
    assert not send(999, layout)
    assert send(1, second, "dial-two")
    assert rooms.layout_for(scope) == second
    assert rooms.revision_for(scope) > revision
    rooms.connected("dial-three")
    assert rooms.layout_for(scope) is None
    assert not send(1000, second, "dial-two")
    assert send(1, second, "dial-three")
    assert not send(2, "", "dial-three")
    assert rooms.room_for(scope) is None
    assert not send(1, second, "dial-three")
    assert send(3, second, "dial-three")
    assert not send(3, layout, "dial-three")
    assert rooms.room_for(scope) is None
    rooms.connected("dial-four")
    assert send(5, layout, "dial-four")

    def malformed(dial: str) -> None:
        HubInteractionDispatch.dispatch(
            RemoteEventHandlerInvocation(
                action="room_placement",
                element_id=sid,
                scene_id=sid,
                received_on=dial,
                value={"layout_id": "bad"},
            )
        )

    malformed("dial-three")
    assert rooms.room_for(scope) == blue
    malformed("dial-four")
    assert rooms.room_for(scope) is None
