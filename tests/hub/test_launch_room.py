"""Only a click on this connection can place a new window."""

import pytest

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.show_answered_error import ExpiredLaunchError
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.owner_counts import PushNumber
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.session_callback import SessionCallback
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from punt_lux.wire.operations.render import RenderRequest
from tests.rest._fakes import DEFAULT_CONNECTION, make_client


def test_only_the_first_show_can_assign_a_room() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    client = make_client(factory=factory)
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
        token = store.launches.issue(DEFAULT_CONNECTION, color * 32)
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
    client = make_client(factory=factory)
    initial = {
        "scene_id": "old",
        "elements": [{"kind": "text", "id": "s", "content": "old"}],
    }
    assert client.put("/scenes/old", json=initial).status_code == 200
    store = factory.display
    key = store.launches.issue(DEFAULT_CONNECTION, "a" * 32)
    owner = Scope.in_process(DEFAULT_CONNECTION)
    stranger = Scope.in_process(ConnectionId("other"))
    with pytest.raises(ExpiredLaunchError):
        store.launches.resolve(store, stranger.from_click(key))
    assert store.launches.resolve(store, owner.from_click(key)) == "a" * 32
    stale = owner.from_click(store.launches.issue(DEFAULT_CONNECTION, "b" * 32))
    now += 61
    with pytest.raises(ExpiredLaunchError):
        store.launches.resolve(store, stale)


def test_terminal_open_places_the_registered_window_but_not_a_child() -> None:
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
    assert roles == {"files": True, "panel": False}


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


def test_resident_children_copy_the_current_seat_only_once() -> None:
    class Seats:
        current = "a" * 32

        def room_for(self, scope: Scope) -> str:
            assert scope.connection_id == DEFAULT_CONNECTION
            return self.current

    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    client = make_client(factory=factory)
    seats = Seats()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            type(factory.display), "rooms", property(lambda _: seats), raising=False
        )
        for name, room in (("one", "a"), ("one", "b"), ("two", "b")):
            seats.current = room * 32
            body = {
                "scene_id": name,
                "elements": [{"kind": "text", "id": "x", "content": "panel"}],
            }
            result = client.put(f"/scenes/{name}", json=body)
            assert result.status_code == 200, result.text
    frames = [
        factory.display.frames.presentation_for(sid)
        for sid in factory.display.live_scene_ids()
    ]
    assert {f.initial_room for f in frames} == {"a" * 32, "b" * 32}
    assert not any(f.launch_seat for f in frames)
