"""Read a real publication without a running Display."""

from __future__ import annotations

from urllib.parse import quote

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.operations.public_scene import PublicScene
from punt_lux.operations.room_access import PlacedFrame, RoomAccess
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.messages.scene import SceneMessage
from punt_lux.wire.model.scope import Scope
from tests.rest._fakes import DEFAULT_CONNECTION, DEFAULT_IDENTITY, make_client


def test_publication() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    client = make_client(factory=store)
    body = {
        "scene_id": "results",
        "elements": [
            {
                "kind": "table",
                "id": "failures",
                "columns": ["Test"],
                "rows": [["test_save"]],
            },
            {
                "kind": "input_text",
                "id": "field",
                "label": "Password",
                "value": "secret",
            },
        ],
    }
    response = client.put("/scenes/results", json=body)
    assert response.status_code == 200, response.text
    sid = SceneId(ConnectionScopedId.compose(DEFAULT_CONNECTION, "results"))
    held = store.display.frames.presentation_for(sid)
    wire = held.message(sid, []).to_dict()
    assert wire["frame_provenance"] == {
        "host": "test-host",
        "client": "rest-test",
        "project": "lux",
        "passive": False,
    }
    assert SceneMessage.from_dict(wire).frame_provenance == held.provenance
    scene = PublicScene.read(sid, store.display.scene_roots(sid))
    assert scene.elements[0].resolved_props["rows"] == [["test_save"]]
    assert "secret" not in scene.model_dump_json()


def test_unplaced_reader_gets_no_display_fallback() -> None:
    client = make_client()
    for path in ("/frames", "/display/frames", "/frames/missing"):
        response = client.get(path)
        assert response.status_code == 404
        assert "frame unavailable" in response.text


class Placement:
    def __init__(self, store: HubStoreFactory) -> None:
        self.key = ConnectionScopedId.compose(DEFAULT_CONNECTION, "panel")
        self.frame = PlacedFrame(
            self.key, store.display.frames.generation_of(self.key), True
        )
        self.revision = 0
        self.moving = False

    def snapshot(self, scope: Scope) -> RoomAccess | None:
        if scope.connection_id == DEFAULT_CONNECTION:
            return None
        if self.moving:
            self.revision += 1
        return RoomAccess(str(self.revision), (self.frame,))


def test_reader_sees_only_live_placed_output() -> None:
    now = 0.0
    store = HubStoreFactory(GraceSetting(GracePeriod.default()), clock=lambda: now)
    writer = make_client(factory=store)
    for name in ("results", "details"):
        body = {
            "scene_id": name,
            "frame": {"frame_id": "panel", "ttl_seconds": 5},
            "elements": [
                {
                    "kind": "table",
                    "id": "failures",
                    "columns": ["Test"],
                    "rows": [["test_save"]],
                }
            ],
        }
        assert writer.put(f"/scenes/{name}", json=body).is_success
    rooms = Placement(store)
    reader = make_client(
        factory=store,
        rooms=rooms,
        identity=DEFAULT_IDENTITY | {"X-Lux-Client-Name": "Bob"},
    )
    listing = reader.get("/frames").json()
    assert listing["coverage"] == "local"
    [frame] = listing["frames"]
    assert frame["minimized"] is True
    assert frame["provenance"]["client"] == "rest-test"
    path = "/frames/" + quote(frame["frame_id"])
    inspected = reader.get(path).json()
    assert [scene["scene_id"] for scene in inspected["scenes"]] == [
        "results",
        "details",
    ]
    assert "test_save" in str(inspected)
    assert not reader.post("/display/frames/panel/remove").is_success
    missing = reader.get("/frames/missing").json()
    rooms.moving = True
    assert reader.get(path).json() == reader.get("/frames").json() == missing
    rooms.moving = False
    now = 6
    assert reader.get(path).json() == missing
    assert store.display.frames.expire_due()
    assert writer.put("/scenes/details", json=body).is_success
    assert reader.get(path).json() == missing
