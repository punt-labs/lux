"""A frame inherits only its creator's placement at the time of creation."""

from __future__ import annotations

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.messages.scene import SceneMessage
from punt_lux.wire.model.room_placement import RoomPlacement
from tests.rest._fakes import DEFAULT_CONNECTION, make_client


def test_independent_launch_and_unplaced_origin_remain_distinct_on_wire() -> None:
    for assignment in (None, "", "a" * 32):
        message = SceneMessage(
            id="scene", frame_id="frame", elements=[], frame_room=assignment
        )
        assert SceneMessage.from_dict(message.to_dict()).frame_room == assignment


def test_new_child_inherits_an_explicit_placement_once() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    client = make_client(factory=factory)
    rooms = factory.display.rooms
    frames = factory.display.frames
    blue = "a" * 32
    gold = "b" * 32

    def show(name: str) -> str:
        response = client.put(
            f"/scenes/{name}",
            json={
                "scene_id": name,
                "elements": [{"kind": "text", "id": "a", "content": "status"}],
            },
        )
        assert response.status_code == 200
        return ConnectionScopedId.compose(DEFAULT_CONNECTION, name)

    window = show("writer")
    original = RoomPlacement(
        generation=frames.generation_of(window),
        layout_id="d" * 32,
        serial=1,
        room=blue,
        minimized=False,
        user_placed=True,
    )
    assert rooms.receive(window, window, original)
    panel = show("panel")
    with factory.display.write_lock():
        rooms.inherit(panel, blue)
        rooms.inherit(panel, gold)
    assert rooms.frame_room(panel) == blue
    assert rooms.receive(
        window, window, original.model_copy(update={"room": gold, "serial": 2})
    )
    assert rooms.frame_room(show("panel")) == blue
    assert rooms.frame_room(show("another")) == gold
    message = frames.presentation_for(SceneId(panel)).message(panel, [])
    assert SceneMessage.from_dict(message.to_dict()).frame_room == blue
