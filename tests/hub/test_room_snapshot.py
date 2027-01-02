"""Read live Room assignments through the Hub and its public REST routes."""

from __future__ import annotations

from cProfile import Profile
from typing import TYPE_CHECKING

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_composition import HubComposition
from punt_lux.hub.hub_store_factory import HubStoreFactory, hub_display
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.operations.room_requests import RoomAccess
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.identity_headers import ClientHeaders
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.model.scope import Scope
from tests.hub.test_room_placement import BLUE, GOLD
from tests.rest._fakes import make_client

if TYPE_CHECKING:
    from punt_lux.hub.hub_display import HubDisplay


class Resident:
    def __init__(self, store: HubStoreFactory, name: str) -> None:
        identity = ClientIdentity(kind="cli", name=name, host="okinos", repo="/w/lux")
        self.scope = Scope.in_process(identity.connection_id)
        self.client = make_client(
            factory=store,
            identity=ClientHeaders.to_wire(identity),
            rooms=RoomAccess(store.display, store.display.rooms),
        )
        self.display: HubDisplay = store.display
        self.serial = 0
        store.lifecycle.identify(identity.connection_id, identity, UNOBSERVED)
        window = ConnectionScopedId.compose(identity.connection_id, "anchor")
        self.display.show_scene(
            self.scope,
            SceneId(window),
            [TextElement(id="body", content="outside window")],
            ScenePresentation(window, frame_title="anchor"),
        )

    def show(self, name: str) -> None:
        response = self.client.put(
            f"/scenes/{name}",
            json={
                "scene_id": name,
                "elements": [
                    {
                        "kind": "table",
                        "id": "tests",
                        "columns": ["Name"],
                        "rows": [["test_save"]],
                    }
                ],
            },
        )
        assert response.is_success, response.text

    def move(self, room: str, name: str = "anchor", *, minimized: bool = False) -> None:
        frame = ConnectionScopedId.compose(self.scope.connection_id, name)
        self.serial += 1
        decision = RoomPlacement(
            layout_id="c" * 32,
            generation=self.display.frames.generation_of(frame),
            serial=self.serial,
            room=room,
            minimized=minimized,
            user_placed=True,
        )
        assert self.display.rooms.receive(frame, frame, decision)


def test_production_ports_bind_the_store() -> None:
    assert HubComposition.ports().rooms is hub_display.rooms


def test_room_snapshot_takes_a_bounded_number_of_store_walks() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    alice = Resident(store, "Alice")
    alice.move(BLUE)

    def walks() -> int:
        with Profile() as profile:
            snapshot = store.display.rooms.snapshot(alice.scope)
        assert snapshot is not None
        return sum(
            entry.callcount
            for entry in profile.getstats()
            if getattr(entry.code, "co_name", "") == "scenes_in_frame"
        )

    baseline = walks()
    for number in range(20):
        alice.show(f"report-{number}")
    assert walks() <= baseline + 1


def test_expired_reader_cannot_read_before_the_sweep() -> None:
    now = 0.0
    store = HubStoreFactory(GraceSetting(GracePeriod.default()), clock=lambda: now)
    bob = Resident(store, "Bob")
    bob.move(BLUE)
    response = bob.client.put(
        "/scenes/anchor",
        json={
            "scene_id": "anchor",
            "frame": {"ttl_seconds": 1},
            "elements": [{"id": "live", "kind": "text", "content": "here"}],
        },
    )
    assert response.is_success
    assert bob.client.get("/frames").is_success
    now = 2.0
    assert bob.client.get("/frames").status_code == 404


def test_read_real_room_before_and_after_display_decisions() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    alice = Resident(store, "Alice")
    bob = Resident(store, "Bob")
    assert bob.client.get("/frames").status_code == 404
    alice.move(BLUE)
    bob.move(BLUE)
    alice.show("results")
    sid = SceneId(ConnectionScopedId.compose(alice.scope.connection_id, "results"))
    held = store.display.frames.recorded(sid)
    assert held.initial_room == BLUE
    assert held.message(sid, store.display.scene_roots(sid)).frame_room == BLUE
    listing = bob.client.get("/frames")
    assert listing.is_success, listing.text
    [panel] = [f for f in listing.json()["frames"] if f["title"] == "results"]
    assert panel["provenance"]["client"] == "Alice"
    path = "/frames/" + panel["frame_id"]
    alice.move(BLUE, "results", minimized=True)
    inspected = bob.client.get(path)
    assert inspected.json()["minimized"] is True
    assert "test_save" in inspected.text
    alice.move(GOLD, "results")
    assert bob.client.get(path).content == bob.client.get("/frames/missing").content
    bob.move(GOLD)
    assert bob.client.get(path).is_success
    bob.move(GOLD, minimized=True)
    assert bob.client.get(path).status_code == 404
