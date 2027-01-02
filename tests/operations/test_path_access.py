"""The ticket, rather than the provider's untrusted origin, places its window."""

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
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.ids import ElementId, SceneId
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.session_callback import SessionCallback
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from punt_lux.wire.operations import OpError, RenderRequest, SceneShown
from tests.rest._fakes import Recorder, SilentListener


def test_provider_must_use_clicked_room_not_the_provider_header() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    access = RoomAccess(store, store.rooms)
    ops = SceneOperations(
        SceneOperationsDeps(store, Recorder(), hub_element_factory, Hub()), access
    )
    caller = ClientIdentity(kind="cli", name="cli")
    factory.lifecycle.identify(caller.connection_id, caller, UNOBSERVED)
    scene = SceneId(ConnectionScopedId.compose(caller.connection_id, "shell"))
    session = "0a1b2c3d.1"
    caller_scope = Scope.in_process(caller.connection_id)
    original = store.show_scene(
        caller_scope,
        scene,
        [TerminalElement(id="t", session=session)],
        ScenePresentation(scene),
    )
    assert store.rooms.receive(
        scene,
        scene,
        RoomPlacement(
            layout_id="1" * 32,
            generation=original,
            room="a" * 32,
            serial=1,
            minimized=False,
            user_placed=True,
        ),
    )
    scope = store.rooms.terminal_click(scene, ElementId("t"), session)
    assert scope
    ticket = access.begin(scope)
    assert not isinstance(ticket, OpError)
    app = ClientIdentity(kind="app", name="files")
    owner = app.connection_id
    factory.lifecycle.attach(owner, app, SilentListener(), UNOBSERVED)
    assert (
        factory.lifecycle.register_service(owner, "files", UNOBSERVED) == "registered"
    )
    factory.lifecycle.register_callback(
        owner, SessionCallback(id="open", label="Files", frame_id="browser"), UNOBSERVED
    )
    provider = Scope.in_process(owner).from_terminal(TerminalOrigin("deadbeef.99"))
    assert ticket.dispatch(owner, lambda: "sent") == "sent"
    req = RenderRequest(
        scene_id="browser",
        elements=[{"id": "x", "kind": "text", "content": "ok"}],
        files_permit=ticket.request_id.hex,
    )
    result = ops.render(req, scope=provider)
    assert isinstance(result, SceneShown), result
    name = ConnectionScopedId.compose(owner, "browser")
    assert store.rooms.frame_room(name) == "a" * 32
    assert store.frames.presentation_for(SceneId(name)).launch_seat
    assert isinstance(ops.render(req, scope=provider), OpError)
