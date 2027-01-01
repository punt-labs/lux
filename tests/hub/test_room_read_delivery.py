"""Exercise delivery races against the real placement registry."""

from __future__ import annotations

import pytest

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.public_scene import PublicScene
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.frame_provenance import FrameProvenance
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.messages.scene import SceneMessage
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations.room_frames import RoomScene
from tests.hub.test_room_placement import BLUE, GOLD
from tests.hub.test_room_snapshot import Resident


@pytest.mark.parametrize("transition", ["reader", "panel", "disconnect", "unrelated"])
def test_move_while_expanding_data(
    transition: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    alice = Resident(store, "Alice")
    bob = Resident(store, "Bob")
    other = Resident(store, "Charlie")
    alice.move(BLUE)
    bob.move(BLUE)
    other.move(GOLD)
    alice.show("results")
    frames = bob.client.get("/frames").json()["frames"]
    [panel] = [f for f in frames if f["title"] == "results"]
    path = "/frames/" + panel["frame_id"]
    rooms = store.display.rooms
    prior = rooms.revision_for(bob.scope)
    expand = PublicScene.read

    def read(snapshot: PublicScene) -> RoomScene:
        assert not store.display.write_lock().holds_here()
        if transition == "reader":
            bob.move(GOLD)
            bob.move(BLUE)
        elif transition == "panel":
            alice.move(GOLD, "results")
            alice.move(BLUE, "results")
        elif transition == "disconnect":
            store.lifecycle.depart(bob.scope.connection_id)
            assert bob.client.get("/room").json()["room_id"] == BLUE
        else:
            other.move(BLUE)
        return expand(snapshot)

    monkeypatch.setattr(PublicScene, "read", read)
    response = bob.client.get(path)
    if transition == "unrelated":
        assert rooms.revision_for(bob.scope) == prior
        assert response.is_success, response.text
    else:
        assert response.status_code == 404
        assert response.content == bob.client.get("/frames/absent").content


def test_new_layout_requires_fresh_placement_even_when_room_id_matches() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    alice = Resident(store, "Alice")
    bob = Resident(store, "Bob")
    alice.move(BLUE)
    bob.move(BLUE)
    alice.show("results")
    listing = bob.client.get("/frames").json()["frames"]
    [panel] = [item for item in listing if item["title"] == "results"]
    path = "/frames/" + panel["frame_id"]
    rooms = store.display.rooms
    rooms.connected("replacement")
    assert bob.client.get(path).status_code == 404
    for resident, name in ((bob, "anchor"), (alice, "results")):
        key = ConnectionScopedId.compose(resident.scope.connection_id, name)
        placement = RoomPlacement(
            room=BLUE,
            layout_id="f" * 32,
            serial=1,
            generation=store.display.frames.generation_of(key),
            user_placed=True,
            minimized=False,
        )
        assert not rooms.receive(key, key, placement, received_on="old")
        assert bob.client.get(path).status_code == 404
        assert rooms.receive(key, key, placement, received_on="replacement")
    assert bob.client.get(path).is_success


def test_passive_restore_uses_same_placement_and_source_as_display() -> None:
    source = FrameProvenance(host="pembroke", client="cron", passive=True)
    saved = source.model_dump_json()
    key = "report-" + "d" * 32
    seen: set[str] = set()
    for _ in range(2):
        store = HubStoreFactory(GraceSetting(GracePeriod.default()))
        bob = Resident(store, "Bob")
        bob.move(BLUE)
        display = store.display
        sid = SceneId(key)
        publisher = Scope.on_behalf_of(ConnectionId("\x1fpassive"))
        generation = display.show_scene(
            publisher,
            sid,
            [
                TextElement.from_dict(
                    {"kind": "text", "id": "data", "content": "Host: forged"}
                )
            ],
            ScenePresentation(
                key,
                frame_title="Daily",
                provenance=FrameProvenance.model_validate_json(saved),
            ),
        )
        assert "Daily" not in bob.client.get("/frames").text
        assert display.rooms.receive(
            key,
            key,
            RoomPlacement(
                layout_id="c" * 32,
                room=BLUE,
                minimized=True,
                serial=1,
                generation=generation,
                user_placed=True,
            ),
        )
        frames = bob.client.get("/frames").json()["frames"]
        [daily] = [f for f in frames if f["title"] == "Daily"]
        assert daily["minimized"]
        assert daily["provenance"] == source.model_dump()
        assert daily["frame_id"] not in seen
        seen.add(daily["frame_id"])
        page = bob.client.get("/frames/" + daily["frame_id"]).json()
        assert page["provenance"] == daily["provenance"]
        message = display.frames.presentation_for(sid).message(
            sid, display.scene_roots(sid), generation=generation
        )
        assert SceneMessage.from_dict(message.to_dict()).frame_provenance == source
