"""Read a real publication through the Hub without a running Display."""

from __future__ import annotations

from urllib.parse import quote

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.room_snapshot import PlacedFrame
from punt_lux.operations.public_scene import PublicScene
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.frame_provenance import FrameProvenance
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.messages.scene import SceneMessage
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.model.scope import Scope
from tests.hub.test_room_placement import BLUE, GOLD
from tests.hub.test_room_snapshot import Resident
from tests.rest._fakes import DEFAULT_CONNECTION, make_client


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
            {
                "kind": "group",
                "id": "nested",
                "children": [
                    {
                        "kind": "button",
                        "id": "send",
                        "label": "Send",
                        "publish": {
                            "topic": "private",
                            "payload": {"update_token": "secret"},
                        },
                    }
                ],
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
    scene = PublicScene.from_roots(sid, store.display.scene_roots(sid)).read()
    assert scene.elements[0].resolved_props["rows"] == [["test_save"]]
    assert scene.elements[0].resolved_props["selection_mode"] == "none"
    assert scene.elements[0].resolved_props["selected_row_ids"] == []
    assert scene.elements[2].children[0].resolved_props["label"] == "Send"
    assert "publish" not in scene.model_dump_json()
    assert "secret" not in scene.model_dump_json()


def test_unplaced_reader_gets_no_display_fallback() -> None:
    client = make_client()
    for path in ("/frames", "/frames/missing"):
        response = client.get(path)
        assert response.status_code == 404
        assert "frame unavailable" in response.text


def test_datasets_remain_readable_after_the_store_replaces_the_scene() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    client = make_client(factory=store)
    series = {"label": "Builds", "type": "line", "x": [1, 2], "y": [4, 5]}
    body = {
        "scene_id": "history",
        "elements": [
            {"kind": "plot", "id": "counts", "series": [series]},
            {"kind": "log", "id": "log", "lines": ["failed"]},
            {"kind": "tree", "id": "tree", "nodes": [{"id": "one", "label": "suite"}]},
        ],
    }
    response = client.put("/scenes/history", json=body)
    assert response.is_success, response.text
    sid = SceneId(ConnectionScopedId.compose(DEFAULT_CONNECTION, "history"))
    snapshot = PublicScene.from_roots(sid, store.display.scene_roots(sid))
    assert client.delete("/scenes/history").is_success
    plot, log, tree = snapshot.read().elements
    assert plot.resolved_props["series"] == [series]
    assert "x_axis" in plot.resolved_props
    assert "filter" in tree.resolved_props
    assert "failed" in log.model_dump_json()
    assert "suite" in tree.model_dump_json()


def place_output(
    store: HubStoreFactory, frame: str, scene: str, room: str
) -> PlacedFrame:
    key = ConnectionScopedId.compose(DEFAULT_CONNECTION, frame)
    sid = ConnectionScopedId.compose(DEFAULT_CONNECTION, scene)
    generation = store.display.frames.generation_of(key)
    decision = RoomPlacement(
        layout_id="c" * 32, room=room, generation=generation, serial=1, minimized=True
    )
    assert store.display.rooms.receive(key, sid, decision)
    return PlacedFrame(key, generation, True, decision.serial)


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
    place_output(store, "panel", "details", BLUE)
    bob = Resident(store, "Bob")
    bob.move(BLUE)
    reader = bob.client
    listing = reader.get("/frames").json()
    assert listing["coverage"] == "local"
    [frame] = [f for f in listing["frames"] if f["title"] == "details"]
    assert str(DEFAULT_CONNECTION) not in frame["frame_id"]
    assert frame["minimized"] is True
    assert frame["provenance"]["client"] == "rest-test"
    assert frame["title"] == "details"
    legacy = reader.get("/display/frames").json()
    assert legacy["frames"][0]["visibility"] == "docked"
    assert legacy["frames"][0]["scene_ids"] == ["results", "details"]
    path = "/frames/" + quote(frame["frame_id"])
    inspected = reader.get(path).json()
    assert inspected["title"] == "details"
    assert [scene["scene_id"] for scene in inspected["scenes"]] == [
        "results",
        "details",
    ]
    assert "test_save" in str(inspected)
    assert not reader.post("/display/frames/panel/remove").is_success
    assert not reader.post(f"/display{path}/end").is_success
    missing = reader.get("/frames/missing").json()
    bob.move(BLUE, minimized=True)
    assert reader.get(path).json() == reader.get("/frames").json() == missing
    bob.move(BLUE)
    now = 6
    assert reader.get(path).json() == missing
    assert store.display.frames.expire_due()
    assert writer.put("/scenes/details", json=body).is_success
    assert reader.get(path).json() == missing
    place_output(store, "panel", "details", BLUE)
    [replacement] = [
        f for f in reader.get("/frames").json()["frames"] if f["title"] == "details"
    ]
    assert replacement["frame_id"] != frame["frame_id"]
    assert reader.get(path).json() == missing
    assert reader.get("/frames/" + replacement["frame_id"]).is_success


def test_foreign_frame_and_missing_frame_have_identical_refusals() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    writer = make_client(factory=store)
    for panel in ("panel", "foreign"):
        body = {
            "scene_id": panel,
            "title": panel,
            "elements": [{"kind": "text", "id": "result", "content": panel}],
        }
        assert writer.put(f"/scenes/{panel}", json=body).is_success
    bob = Resident(store, "Bob")
    bob.move(BLUE)
    reader = bob.client
    place_output(store, "panel", "panel", BLUE)
    foreign = place_output(store, "foreign", "foreign", GOLD)
    assert "foreign" not in reader.get("/frames").text
    response = reader.get(f"/frames/{foreign.public_id}")
    assert response.status_code == 404
    assert response.content == reader.get("/frames/missing").content


def test_recovery_preserves_passive_source_and_reuse_drops_it() -> None:
    first = HubStoreFactory(GraceSetting(GracePeriod.default()))
    writer = make_client(factory=first)
    body = {
        "scene_id": "results",
        "elements": [{"kind": "text", "id": "test", "content": "ok"}],
    }
    assert writer.put("/scenes/results", json=body).is_success
    roots = first.display.scene_roots(
        SceneId(ConnectionScopedId.compose(DEFAULT_CONNECTION, "results"))
    )
    source = FrameProvenance(host="server", client="cron", passive=True)
    sid = SceneId("daily")
    scope = Scope.on_behalf_of(DEFAULT_CONNECTION)
    restored = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    saved = ScenePresentation("daily", provenance=source)
    wire = saved.message(sid, roots).to_dict()
    assert "project" not in wire["frame_provenance"]
    recovered = SceneMessage.from_dict(wire)
    restored.show_scene(
        scope,
        sid,
        recovered.elements,
        ScenePresentation("daily", provenance=recovered.frame_provenance),
    )
    held = restored.frames.presentation_for(sid)
    assert held.provenance == source
    assert (
        PublicScene.from_roots(sid, restored.scene_roots(sid)).read().scene_id
        == "daily"
    )
    restored.show_scene(scope, sid, recovered.elements, ScenePresentation("daily"))
    assert restored.frames.presentation_for(sid).provenance == source
    restored.frames.remove_frame("daily")
    restored.show_scene(
        Scope.in_process(DEFAULT_CONNECTION), sid, recovered.elements, saved
    )
    assert restored.frames.presentation_for(sid).provenance != source
