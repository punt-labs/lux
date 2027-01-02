"""Verify the launch and maintenance paths against the active Room guard."""

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.operations.room_requests import RoomAccess
from punt_lux.operations.scene_deps import SceneOperationsDeps
from punt_lux.operations.scenes import SceneOperations
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.session_callback import SessionCallback
from punt_lux.wire.operations import OpError, RenderRequest, SceneShown
from tests.rest._fakes import Recorder, SilentListener


def test_admission() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    access = RoomAccess(store, store.rooms)
    ops = SceneOperations(
        SceneOperationsDeps(store, Recorder(), hub_element_factory, Hub()), access
    )
    app = ClientIdentity(kind="app", name="music")
    owner = app.connection_id
    scope = Scope.in_process(owner)
    factory.lifecycle.attach(owner, app, SilentListener(), UNOBSERVED)
    factory.lifecycle.register_callback(
        owner, SessionCallback(id="open", label="Music", frame_id="player"), UNOBSERVED
    )
    player = ConnectionScopedId.compose(owner, "player")

    def request(scene: str, frame: str) -> RenderRequest | OpError:
        return RenderRequest.parse(
            {
                "scene_id": scene,
                "frame": {"frame_id": frame},
                "elements": [{"id": "x", "kind": "text", "content": "Title"}],
            }
        )

    show = request("song", "player")
    click = scope.from_click(store.launches.issue(owner, "a" * 32, "open"))
    assert isinstance(access.begin(click), OpError)
    assert isinstance(ops.render(show, scope=scope), OpError)
    assert isinstance(ops.render(show, scope=scope.from_click("forged")), OpError)
    assert isinstance(ops.render(request("other", "other"), scope=click), OpError)
    result = ops.render(show, scope=click)
    assert isinstance(result, SceneShown), result
    assert store.rooms.frame_room(player) is None
    song = ConnectionScopedId.compose(owner, "song")
    assert store.rooms.receive(
        player,
        song,
        RoomPlacement(
            layout_id="1" * 32,
            room="a" * 32,
            serial=1,
            minimized=False,
            generation=store.frames.generation_of(player),
        ),
    )
    assert store.rooms.frame_room(player) == "a" * 32
    assert isinstance(access.begin(scope), OpError)
    assert isinstance(ops.render(show, scope=click), OpError)
    assert isinstance(ops.render(show, scope=scope), SceneShown)
    assert isinstance(ops.render(request("tab", "player"), scope=scope), OpError)
    assert isinstance(ops.render(request("song", "other"), scope=scope), OpError)
    assert isinstance(ops.render(request("other", "other"), scope=scope), OpError)
    ops.clear(scene_id="song", scope=scope)
    assert isinstance(ops.render(show, scope=scope), OpError)
    assert not store.live_scene_ids()
