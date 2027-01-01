"""One service owns two writer windows and a separate output panel."""

from __future__ import annotations

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.identity_headers import ClientHeaders
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.session_callback import CallbackInvocation, SessionCallback
from tests.rest._fakes import SilentListener, make_client


def test_service_windows_and_output_have_distinct_roles() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    app = ClientIdentity(kind="app", name="browser")
    factory.lifecycle.attach(app.connection_id, app, SilentListener(), UNOBSERVED)
    client = make_client(factory=factory, identity=ClientHeaders.to_wire(app))
    scope = Scope.in_process(app.connection_id)
    blue, gold = "a" * 32, "b" * 32

    def show(name: str, room: str = "") -> str:
        if room:
            factory.lifecycle.register_callback(
                app.connection_id,
                SessionCallback(id=name, label=name, frame_id=name),
                UNOBSERVED,
            )
        headers = (
            {"X-Lux-Launch": store.launches.issue(app.connection_id, room, name)}
            if room
            else {}
        )
        data = {
            "scene_id": name,
            "elements": [{"kind": "text", "id": "s", "content": name}],
        }
        response = client.put(f"/scenes/{name}", json=data, headers=headers)
        assert response.status_code == 200, response.text
        return ConnectionScopedId.compose(app.connection_id, name)

    def place(frame: str, room: str, serial: int, *, dock: bool = False) -> None:
        decision = RoomPlacement(
            layout_id="1" * 32,
            generation=store.frames.generation_of(frame),
            serial=serial,
            room=room,
            minimized=dock,
        )
        assert store.rooms.receive(frame, frame, decision)

    panel = show("panel")
    first, second = show("first", blue), show("second", gold)
    place(first, blue, 1)
    place(second, gold, 2)
    place(panel, blue, 3, dock=True)
    assert store.rooms.frame_room(panel) == blue
    assert store.rooms.window_room(scope, panel) is None
    assert store.rooms.room_for(scope) is None
    assert store.rooms.window_room(scope, first) == blue
    assert store.rooms.window_room(scope, second) == gold
    assert (
        store.rooms.window_room(Scope.in_process(ConnectionId("other")), first) is None
    )
    place(first, blue, 4, dock=True)
    assert store.rooms.window_room(scope, first) is None
    assert store.rooms.window_room(scope, second) == gold
    place(first, gold, 5)
    show("first")
    assert store.frames.presentation_for(SceneId(first)).initial_room == gold
    assert store.rooms.frame_room(panel) == blue
    store.rooms.connected("replacement")
    assert store.rooms.window_room(scope, first) is None
    assert store.rooms.frame_room(panel) is None
    assert not store.rooms.receive(
        first,
        first,
        RoomPlacement(
            generation=store.frames.generation_of(first),
            serial=100,
            room=blue,
            layout_id="1" * 32,
            minimized=False,
        ),
        received_on="retired",
    )
    assert store.rooms.window_room(scope, first) is None


def test_callback_and_maintenance_are_scoped_to_one_window_lifetime() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    app = ClientIdentity(kind="app", name="reader")
    owner = app.connection_id
    client = make_client(factory=factory, identity=ClientHeaders.to_wire(app))
    scope = Scope.in_process(owner)
    callback = SessionCallback(id="open-a", label="Open A", frame_id="a")
    factory.lifecycle.attach(owner, app, SilentListener(), UNOBSERVED)
    factory.lifecycle.register_callback(owner, callback, UNOBSERVED)
    a = SceneId(ConnectionScopedId.compose(owner, "a"))
    b = SceneId(ConnectionScopedId.compose(owner, "b"))
    key = store.launches.issue(owner, "a" * 32, callback.id)
    clicked = scope.from_click(key)
    invocation = CallbackInvocation(owner, callback.id, key)
    assert invocation == CallbackInvocation(owner, callback.id)
    assert store.launches.delivers(invocation)
    assert not store.launches.delivers(CallbackInvocation(owner, "open-b", key))
    assert not store.launches.delivers(CallbackInvocation(owner, callback.id, "forged"))
    assert key and store.launches.permits(clicked, a, a)
    assert not store.launches.permits(clicked, b, b)
    assert not store.launches.maintains(scope, a, a)
    permit = store.launches.admit(clicked, a, a)
    assert permit is not None
    assert not permit.take(clicked, b, b)
    assert not permit.take(clicked, a, a)
    assert store.rooms.room_for(clicked) is None
    body = {
        "scene_id": "a",
        "elements": [{"kind": "text", "id": "content", "content": "a"}],
    }
    assert (
        client.put("/scenes/a", json=body, headers={"X-Lux-Launch": key}).status_code
        == 200
    )
    assert not store.launches.permits(clicked, a, a)
    assert not store.launches.delivers(invocation)
    assert store.launches.maintains(scope, a, a)
    refresh = store.launches.admit(scope, a, a)
    assert refresh is not None
    assert not store.launches.maintains(scope, a, b)
    assert not store.launches.maintains(scope, b, a)
    assert not store.launches.maintains(scope, b, b)
    pending = scope.from_click(store.launches.issue(owner, "b" * 32, callback.id))
    assert store.launches.permits(pending, a, a)
    # This test listener has no private window credential. Only the Display
    # can close this showing; a matching app name cannot clear its scene.
    assert client.delete("/scenes/a").status_code == 404
    assert store.launches.maintains(scope, a, a)
    store.frames.end_frame(a, a, store.frames.generation_of(a))
    assert not store.launches.maintains(scope, a, a)
    assert not store.launches.permits(pending, a, a)
    replacement = store.launches.issue(owner, "b" * 32, callback.id)
    assert (
        client.put(
            "/scenes/a", json=body, headers={"X-Lux-Launch": replacement}
        ).status_code
        == 200
    )
    assert not refresh.take(scope, a, a)
    assert store.frames.presentation_for(a).initial_room == "b" * 32
    assert store.rooms.frame_room(a) is None
    assert store.rooms.receive(
        a,
        a,
        RoomPlacement(
            generation=store.frames.generation_of(a),
            serial=1,
            room="b" * 32,
            layout_id="1" * 32,
            minimized=False,
        ),
    )
    assert store.rooms.frame_room(a) == "b" * 32
    late = scope.from_click(store.launches.issue(owner, "a" * 32, callback.id))
    factory.lifecycle.attach(owner, app, SilentListener(), UNOBSERVED)
    factory.lifecycle.register_callback(owner, callback, UNOBSERVED)
    assert not store.launches.permits(late, a, a)


def test_display_replacement_revokes_a_pending_launch_and_rejects_late_clicks() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    app = ClientIdentity(kind="app", name="viewer")
    owner = app.connection_id
    factory.lifecycle.attach(owner, app, SilentListener(), UNOBSERVED)
    callback = SessionCallback(id="new", label="New")
    factory.lifecycle.register_callback(owner, callback, UNOBSERVED)
    store.rooms.connected("old")
    key = store.launches.issue(owner, "a" * 32, callback.id, received_on="old")
    action = CallbackInvocation(owner, callback.id, key)
    assert store.launches.delivers(action)
    store.rooms.connected("new")
    assert not store.launches.delivers(action)
    assert not store.launches.issue(owner, "b" * 32, callback.id, received_on="old")
    fresh = store.launches.issue(owner, "b" * 32, callback.id, received_on="new")
    assert fresh
    store.rooms.malformed("new")
    assert not store.launches.delivers(CallbackInvocation(owner, callback.id, fresh))
    assert not store.launches.issue(owner, "b" * 32, callback.id, received_on="new")
