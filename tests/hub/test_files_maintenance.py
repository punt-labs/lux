"""Check Files credentials and showing lifetimes on an isolated Hub."""

from fastapi.testclient import TestClient

from punt_lux.hub.files_maintenance import FilesMaintenance
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.client_host import ClientHost
from punt_lux.kernel.local_host import LocalHost
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.identity_headers import ClientHeaders
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.model.scope import Scope
from tests.hub.test_ws_listen import _wired
from tests.rest._fakes import DEFAULT_CONNECTION


def test_socket_credential_expires_even_when_the_same_holder_reconnects() -> None:
    wired = _wired()
    files = wired.display.files
    identity = ClientIdentity(kind="app", name="Files", host=LocalHost.name())
    owner = identity.connection_id
    headers = ClientHeaders.to_wire(identity) | {"X-Lux-Files-Provider": "1"}
    local = ClientHost("127.0.0.1")
    caller = Scope.observed(owner, local)
    with TestClient(wired.client.app, client=(local.address, 50000)) as client:
        with client.websocket_connect("/ws", headers=headers) as ws:
            token = ws.receive_json()["files_session"]
            holder = caller.from_provider(token)
            status = wired.lifecycle.register_service(owner, "files", local)
            assert status == "registered"
            with wired.display.write_lock():
                assert files.serves(owner) and files.authentic(holder)
                assert not files.authentic(caller.from_provider("é"))
                foreign = Scope.observed(DEFAULT_CONNECTION, local)
                assert not files.authentic(foreign.from_provider(token))
                remote = Scope.observed(owner, ClientHost("192.0.2.1"))
                assert not files.authentic(remote.from_provider(token))
        assert not files.authentic(holder)
        with client.websocket_connect("/ws", headers=headers) as replacement:
            fresh = replacement.receive_json()["files_session"]
            with wired.display.write_lock():
                assert files.authentic(caller.from_provider(fresh))
                assert not files.authentic(holder)


def test_public_and_maintenance_registrations_must_share_one_listener() -> None:
    wired = _wired()
    files = wired.display.files
    local = ClientHost("127.0.0.1")
    maintenance = ClientIdentity(kind="app", name="Files", host=LocalHost.name())
    public = ClientIdentity(kind="app", name="Viewer", host=LocalHost.name())
    headers = ClientHeaders.to_wire(maintenance) | {"X-Lux-Files-Provider": "1"}
    with (
        TestClient(wired.client.app, client=(local.address, 50000)) as client,
        client.websocket_connect("/ws", headers=headers) as ws,
    ):
        caller = Scope.observed(maintenance.connection_id, local)
        holder = caller.from_provider(ws.receive_json()["files_session"])
        assert files.authentic(holder)
        with client.websocket_connect(
            "/ws", headers=ClientHeaders.to_wire(public)
        ) as viewer:
            assert viewer.receive_json()["kind"] == "ready"
            status = wired.lifecycle.register_service(
                public.connection_id, "files", local
            )
            assert status == "registered"
            with wired.display.write_lock():
                assert files.serves(maintenance.connection_id)
                assert not files.authentic(holder)
        assert files.authentic(holder)


def test_inventory_excludes_other_owners_extra_tabs_and_reopened_showings() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    display = store.display
    # Keep the binding across teardown to exercise the generation check alone.
    files = FilesMaintenance(store.lifecycle, store.clients, display.frames)
    scope = Scope.in_process(DEFAULT_CONNECTION)
    local = "files-012345abcdef"
    assert files.valid(local)
    for malformed in (local[:-1], local + "0", local + "\n", "files-012345ABCDEF"):
        assert not files.valid(malformed)
    scene = SceneId(ConnectionScopedId.compose(DEFAULT_CONNECTION, local))
    tab = SceneId(ConnectionScopedId.compose(DEFAULT_CONNECTION, "extra"))
    other = ClientIdentity(kind="app", name="Other").connection_id
    foreign = SceneId(ConnectionScopedId.compose(other, "files-aaaaaaaaaaaa"))
    with display.write_lock():
        display.show_scene(
            scope,
            scene,
            [TextElement(id="body", content="a")],
            ScenePresentation(scene),
        )
        display.show_scene(
            Scope.in_process(other),
            foreign,
            [TextElement(id="foreign", content="b")],
            ScenePresentation(foreign),
        )
        files.bind(scene)
        files.bind(foreign)
        assert files.bound(foreign)
        assert files.scenes(DEFAULT_CONNECTION) == (local,)
        assert display.frames.remove_frame(scene) == {scene}
        display.show_scene(
            scope,
            scene,
            [TextElement(id="next", content="new")],
            ScenePresentation(scene),
        )
        assert not files.bound(scene)
        files.bind(scene)
        assert files.scenes(DEFAULT_CONNECTION) == (local,)
        files.removed(scene)
        assert files.scenes(DEFAULT_CONNECTION) == ()
        files.bind(scene)
        assert files.bound(scene)
        display.show_scene(
            scope, tab, [TextElement(id="tab", content="c")], ScenePresentation(scene)
        )
        assert files.scenes(DEFAULT_CONNECTION) == ()
        assert files.scenes(other) == ("files-aaaaaaaaaaaa",)
