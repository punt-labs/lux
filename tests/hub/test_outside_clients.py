"""An outside process can gain a place only through a user decision."""

from __future__ import annotations

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.identity_headers import ClientHeaders
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.session_callback import SessionCallback
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from tests.rest._fakes import DEFAULT_CONNECTION, SilentListener, make_client

BLUE = "a" * 32
SESSION = "0a1b2c3d.1"


def test_only_user_placement_can_seat_an_outside_client() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    client = make_client(factory=factory)
    result = client.put(
        "/scenes/a",
        json={
            "scene_id": "a",
            "elements": [{"kind": "text", "id": "a", "content": "editor"}],
        },
    )
    assert result.status_code == 200
    (sid,) = factory.display.live_scene_ids()
    frame = factory.display.frames.presentation_for(sid).frame_id
    rooms = factory.display.rooms
    generation = factory.display.frames.generation_of(frame)

    def place(serial: int, *, user: bool, minimized: bool = False) -> None:
        assert rooms.receive(
            frame,
            str(sid),
            RoomPlacement(
                generation=generation,
                layout_id="d" * 32,
                serial=serial,
                room=BLUE,
                minimized=minimized,
                user_placed=user,
            ),
        )

    scope = Scope.in_process(DEFAULT_CONNECTION)
    place(1, user=False)
    assert rooms.room_for(scope) is None
    place(2, user=True)
    assert rooms.room_for(scope) == BLUE
    assert rooms.room_for(scope.from_terminal(TerminalOrigin(SESSION))) is None
    assert client.get("/room").json() == {
        "room_id": BLUE,
        "local": ["rest-test"],
        "remote": [],
    }
    prior = rooms.revision_for(scope)
    factory.lifecycle.depart(DEFAULT_CONNECTION)
    assert rooms.room_for(scope) is None
    assert client.get("/room").json() == {
        "room_id": BLUE,
        "local": ["rest-test"],
        "remote": [],
    }
    assert rooms.revision_for(scope) > prior
    place(3, user=True, minimized=True)
    assert rooms.room_for(scope) is None
    assert rooms.frame_room(frame) is None


def test_service_windows_do_not_seat_the_background_helper() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    app = ClientIdentity(kind="app", name="Files")
    factory.lifecycle.attach(app.connection_id, app, SilentListener(), UNOBSERVED)
    client = make_client(factory=factory, identity=ClientHeaders.to_wire(app))
    rooms = factory.display.rooms
    scope = Scope.in_process(app.connection_id)
    for name, target in (("left", BLUE), ("right", "b" * 32)):
        factory.lifecycle.register_callback(
            app.connection_id,
            SessionCallback(id=name, label=name, frame_id=name),
            UNOBSERVED,
        )
        launch = factory.display.launches.issue(app.connection_id, target, name)
        assert launch
        response = client.put(
            f"/scenes/{name}",
            headers={"X-Lux-Launch": launch},
            json={
                "scene_id": name,
                "elements": [{"kind": "text", "id": "a", "content": name}],
            },
        )
        assert response.status_code == 200
    left, right = sorted(factory.display.live_scene_ids())
    for frame, room in ((left, BLUE), (right, "b" * 32)):
        decision = RoomPlacement(
            generation=factory.display.frames.generation_of(frame),
            layout_id="d" * 32,
            serial=1,
            room=room,
            minimized=False,
        )
        assert rooms.receive(frame, frame, decision)
        assert rooms.window_room(scope, frame) == room
        assert rooms.room_for(scope) is None
        assert rooms.window_room(Scope.in_process(DEFAULT_CONNECTION), frame) is None
    assert rooms.receive(
        right, right, decision.model_copy(update={"serial": 2, "minimized": True})
    )
    assert rooms.window_room(scope, right) is None
    assert rooms.window_room(scope, left) == BLUE
