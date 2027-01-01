"""Only a click on this connection can place a new window."""

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.owner_counts import PushNumber
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.session_callback import SessionCallback
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from punt_lux.wire.operations.render import RenderRequest
from tests.rest._fakes import DEFAULT_CONNECTION, make_client


def test_only_the_first_show_can_assign_a_room() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    client = make_client(factory=factory, listening=True)
    factory.lifecycle.register_callback(
        DEFAULT_CONNECTION,
        SessionCallback(id="play", label="Play", frame_id="music"),
        UNOBSERVED,
    )
    store = factory.display
    body = {
        "scene_id": "music",
        "elements": [{"kind": "text", "id": "x", "content": "music"}],
    }
    assert (
        client.put(
            "/scenes/music", json=body, headers={"X-Lux-Launch": "a" * 32}
        ).status_code
        != 200
    )
    for color in ("a", "b"):
        token = store.launches.issue(DEFAULT_CONNECTION, color * 32, "play")
        headers = {"X-Lux-Launch": token}
        result = client.put("/scenes/music", json=body, headers=headers)
        assert result.status_code == 200, result.text
        (sid,) = store.live_scene_ids()
        assert store.frames.presentation_for(sid).initial_room == "a" * 32
        sent = store.frames.presentation_for(sid).message(sid, [])
        assert sent.to_dict()["launch_seat"] is True
        assert type(sent).from_dict(sent.to_dict()).launch_seat
        other = {**body, "scene_id": "other"}
        assert (
            client.put("/scenes/other", json=other, headers=headers).status_code != 200
        )


def test_launch_expires_and_cannot_cross_connections() -> None:
    now = 1.0
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()), clock=lambda: now)
    client = make_client(factory=factory, listening=True)
    factory.lifecycle.register_callback(
        DEFAULT_CONNECTION, SessionCallback(id="open", label="Open"), UNOBSERVED
    )
    initial = {
        "scene_id": "old",
        "elements": [{"kind": "text", "id": "s", "content": "old"}],
    }
    assert client.put("/scenes/old", json=initial).status_code == 200
    store = factory.display
    key = store.launches.issue(DEFAULT_CONNECTION, "a" * 32, "open")
    owner = Scope.in_process(DEFAULT_CONNECTION)
    stranger = Scope.in_process(ConnectionId("other"))
    target = SceneId(ConnectionScopedId.compose(DEFAULT_CONNECTION, "new"))
    assert not store.launches.permits(stranger.from_click(key), target, target)
    assert store.launches.permits(owner.from_click(key), target, target)
    stale = owner.from_click(store.launches.issue(DEFAULT_CONNECTION, "b" * 32, "open"))
    now += 61
    assert not store.launches.permits(stale, target, target)


def test_origin_header_alone_never_grants_a_writer_role() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    client = make_client(factory=factory, listening=True)
    callback = SessionCallback(id="files", label="Files", frame_id="files")
    factory.lifecycle.register_callback(DEFAULT_CONNECTION, callback, UNOBSERVED)
    for name in ("files", "panel"):
        response = client.put(
            f"/scenes/{name}",
            json={
                "scene_id": name,
                "elements": [{"kind": "text", "id": "s", "content": name}],
            },
            headers=TerminalOrigin("0a1b2c3d.1").to_headers(),
        )
        assert response.status_code == 200, response.text
    roles = {
        str(sid).split("\x1f")[-1]: factory.display.frames.presentation_for(
            sid
        ).launch_seat
        for sid in factory.display.live_scene_ids()
    }
    assert roles == {"files": False, "panel": False}


def test_invalid_click_cannot_advance_the_owners_refresh_number() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    client = make_client(factory=factory)
    body = RenderRequest(
        scene_id="music",
        title="First",
        elements=[{"kind": "text", "id": "song", "content": "Play"}],
    )
    path = "/scenes/music"
    assert client.put(path, json=body.model_dump()).status_code == 200
    newer = body.pushed(PushNumber(nonce="a", number=5))
    denied = client.put(
        path, json=newer.model_dump(), headers={"X-Lux-Launch": "unknown"}
    )
    assert denied.status_code != 200
    refresh = body.model_copy(update={"title": "Second"}).pushed(
        PushNumber(nonce="a", number=4)
    )
    assert client.put(path, json=refresh.model_dump()).status_code == 200
    (sid,) = factory.display.live_scene_ids()
    assert factory.display.frames.presentation_for(sid).title == "Second"
    assert client.delete(path).status_code == 200
    assert client.put(path, json=newer.model_dump()).status_code != 200
    assert not factory.display.live_scene_ids()


def test_provider_uses_the_delegated_room_without_acquiring_it() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    make_client(factory=factory, listening=True)
    provider = (
        Scope.in_process(DEFAULT_CONNECTION)
        .from_terminal(TerminalOrigin("deadbeef.1"))
        .for_provider("a" * 32)
    )
    assert not provider.origin
    assert store.rooms.room_for(provider) is None
    sid = SceneId(ConnectionScopedId.compose(DEFAULT_CONNECTION, "files"))
    request = RenderRequest(scene_id="files", elements=[])
    window = store.launches.place(
        provider, sid, request.presentation().scoped(DEFAULT_CONNECTION)
    )
    assert window.initial_room == "a" * 32
    assert window.launch_seat
