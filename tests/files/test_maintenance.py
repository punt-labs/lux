"""Exercise the daemon's private metadata and write authority over real transports."""

import asyncio
from collections.abc import Mapping

import pytest
import websockets

from punt_lux.client.end_server import EndServer
from punt_lux.client.facade import LuxClient
from punt_lux.client.window_launch import WindowLaunch
from punt_lux.hub import hub_display
from punt_lux.kernel.client_host import ClientHost
from punt_lux.operations.room_requests import RoomAccess
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.identity_headers import ClientHeaders
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from punt_lux.wire.operations import OpError, RenderRequest, UpdateRequest
from punt_lux.wire.operations.render import FrameSpec
from punt_lux_files.repository_browser import RepositoryBrowser
from tests.files.rig import FilesRig, FilesRoom, files_rig, unlisted_rig
from tests.live_luxd import until

pytestmark = pytest.mark.integration


def _check_delivery(scope: Scope, local: str) -> None:
    access = RoomAccess(hub_display, hub_display.rooms)
    before = access.event_visit(scope, local)
    assert before is not None
    (terminal,) = [sid for sid in hub_display.live_scene_ids() if "terminal-" in sid]
    FilesRoom.place(terminal, FilesRoom.room, serial=2)
    assert access.event_visit(scope, local) == before
    (scene,) = [sid for sid in hub_display.live_scene_ids() if sid.endswith(local)]
    FilesRoom.place(scene, "b" * 32, serial=1)
    FilesRoom.place(scene, FilesRoom.room, serial=2)
    assert access.event_visit(scope, local) != before


async def _launch_and_close(rig: FilesRig) -> None:
    who = ClientIdentity(kind="app", name="a-local-provider")
    ready = asyncio.Event()
    launches: asyncio.Queue[WindowLaunch] = asyncio.Queue()

    def clicked(_: str) -> None:
        launches.put_nowait(WindowLaunch.current())

    ends = EndServer(lambda _frame, _generation: None)
    listener = LuxClient.for_identity(who).listener(
        on_connect=ready.set,
        on_callback=clicked,
        on_event=lambda _topic, _payload: None,
        ends=ends,
    )
    listener.maintain_files()
    task = asyncio.create_task(listener.listen())
    try:
        await asyncio.wait_for(ready.wait(), 5)
        provider = LuxClient.for_identity(
            who, provider=listener, ends=ends, origin=TerminalOrigin("deadbeef.9")
        )
        local = "files-abcdef123456"
        registered = await provider.callback.register(local, "demo", frame_id=local)
        assert not isinstance(registered, OpError), registered
        request = RenderRequest(
            scene_id=local,
            elements=[{"kind": "text", "id": "label", "content": "private page"}],
            frame=FrameSpec(lifetime="owned", end_action="owner", frame_title="Books"),
        )
        rig.choose_entry("demo")
        launch = await asyncio.wait_for(launches.get(), 5)
        with launch.serving():
            wrong = request.model_copy(update={"scene_id": "files-999999999999"})
            assert isinstance(await provider.scene.show(wrong), OpError)
        assert rig.scene() is None
        rig.choose_entry("demo")
        launch = await asyncio.wait_for(launches.get(), 5)
        with launch.serving():
            shown = await provider.scene.show(request)
        assert not isinstance(shown, OpError), shown
        change = UpdateRequest.parse([{"id": "label", "set": {"content": "changed"}}])
        assert isinstance(await provider.scene.update(local, change), OpError)
        scene = rig.scene()
        assert scene is not None
        assert not hub_display.frames.presentation_for(scene).origin
        scope = Scope.observed(who.connection_id, ClientHost("127.0.0.1"))
        _check_delivery(scope.from_provider(listener.files_session), local)
        metadata = await provider.files.scenes()
        assert not isinstance(metadata, OpError)
        assert metadata.model_dump() == {"scene_ids": (local,)}
        title = FrameSpec(lifetime="owned", end_action="owner", frame_title="Reading")
        renamed = request.model_copy(update={"frame": title})
        assert not isinstance(await provider.scene.show(renamed), OpError)
        assert "Reading" in await asyncio.to_thread(rig.titles)
        assert not isinstance(await provider.frame.remove(local), OpError)
        assert isinstance(await provider.scene.show(renamed), OpError)
        assert rig.scene() is None
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


def test_only_a_fresh_launch_can_create_the_registered_frame(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with unlisted_rig() as rig:
        monkeypatch.setenv("HOME", str(rig.repo.parent))
        asyncio.run(_launch_and_close(rig))


async def _open_with_conflicting_header(rig: FilesRig, caller: LuxClient) -> None:
    who = ClientIdentity(kind="app", name="files-provider")
    ready = asyncio.Event()
    ends = EndServer(lambda _frame, _generation: None)
    request = RenderRequest(
        scene_id=RepositoryBrowser.scene_id_for(rig.repo),
        elements=[{"kind": "text", "id": "page", "content": "first"}],
        frame=FrameSpec(lifetime="owned", end_action="owner"),
    )

    async def open_path(
        service: str, operation: str, payload: Mapping[str, object]
    ) -> Mapping[str, object]:
        assert (service, operation) == ("files", "open_scoped")
        permit = payload["files_permit"]
        assert isinstance(permit, str)
        show = request.model_copy(update={"files_permit": permit})
        result = await provider.scene.show(show)
        assert not isinstance(result, OpError), result
        return {"path": payload["path"]}

    listener = LuxClient.for_identity(who).listener(
        on_connect=ready.set,
        on_callback=lambda _: None,
        on_event=lambda _topic, _payload: None,
        on_request=open_path,
        ends=ends,
    )
    listener.maintain_files()
    task = asyncio.create_task(listener.listen())
    try:
        await asyncio.wait_for(ready.wait(), 5)
        provider = LuxClient.for_identity(
            who, provider=listener, ends=ends, origin=TerminalOrigin("deadbeef.9")
        )
        assert not isinstance(await provider.service.register("files"), OpError)
        opened = await caller.files.open(str(rig.repo))
        assert not isinstance(opened, OpError), opened
        assert rig.origin_of("demo-repo") == TerminalOrigin(FilesRoom.session)
        assert rig.room_of("demo-repo") == FilesRoom.room
        generation = rig.generation()

        refresh = request.model_copy(
            update={"elements": [{"kind": "text", "id": "page", "content": "next"}]}
        )
        assert not isinstance(await provider.scene.show(refresh), OpError)
        assert rig.words("page") == "next"
        assert rig.generation() == generation
        assert rig.origin_of("demo-repo") == TerminalOrigin(FilesRoom.session)
        assert rig.room_of("demo-repo") == FilesRoom.room
        status = await provider.session.room()
        assert not isinstance(status, OpError) and status.room_id is None
        assert isinstance(await provider.scene.ls(), OpError)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


def test_files_permit_uses_requester_origin_through_provider_refresh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with unlisted_rig() as rig:
        monkeypatch.setenv("HOME", str(rig.repo.parent))
        asyncio.run(_open_with_conflicting_header(rig, rig.person()))


async def _exercise(rig: FilesRig) -> None:
    identity = ClientIdentity(kind="app", name="lux-files", friendly="Files")
    impostor = LuxClient.for_identity(identity)
    assert isinstance(await impostor.files.scenes(), OpError)
    ready = asyncio.Event()
    listener = impostor.listener(
        on_callback=lambda _: None,
        on_event=lambda _topic, _payload: None,
        on_connect=ready.set,
    )
    listener.maintain_files()
    task = asyncio.create_task(listener.listen())
    try:
        await asyncio.wait_for(ready.wait(), 5)
        provider = LuxClient.for_identity(
            identity,
            provider=listener,
            ends=EndServer(lambda _frame, _generation: None),
        )
        result = await provider.files.scenes()
        assert not isinstance(result, OpError), result
        assert result.scene_ids == ()
        roots = await provider.files.checkouts()
        assert not isinstance(roots, OpError), roots
        assert roots.model_dump() == {"roots": (str(rig.repo),)}
        assert isinstance(await impostor.files.scenes(), OpError)
        assert isinstance(await impostor.files.checkouts(), OpError)
        assert isinstance(await provider.session.ls(), OpError)
        assert isinstance(await provider.scene.ls(), OpError)
        assert isinstance(await provider.service.register("unrelated"), OpError)
        assert isinstance(await provider.service.register("files.maintenance"), OpError)
        assert not isinstance(await provider.service.register("files"), OpError)
        attributed = LuxClient.for_identity(
            identity, provider=listener, origin=TerminalOrigin(FilesRoom.session)
        )
        assert isinstance(await attributed.scene.ls(), OpError)
        assert isinstance(await impostor.service.register("files"), OpError)
        request = RenderRequest(
            scene_id="files-0123456789ab",
            elements=[{"kind": "text", "id": "label", "content": "page"}],
            frame=FrameSpec(lifetime="owned", end_action="owner"),
        )
        assert isinstance(await provider.scene.show(request), OpError)
        spoof = request.model_copy(update={"files_permit": "f" * 32})
        assert isinstance(await provider.scene.show(spoof), OpError)
        assert isinstance(await provider.frame.remove(request.scene_id), OpError)
        assert rig.scene() is None
        # Repeating the declared identity cannot displace the live provider or
        # acquire its handshake metadata. A restart waits for the old leg to go.
        headers = ClientHeaders.to_wire(identity) | {"X-Lux-Files-Provider": "1"}
        url = rig.url.replace("http:", "ws:").removesuffix("/mcp") + "/ws"
        async with websockets.connect(url, additional_headers=headers) as other:
            with pytest.raises(websockets.ConnectionClosed):
                await asyncio.wait_for(other.recv(), 3)
        assert not isinstance(await provider.files.scenes(), OpError)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert isinstance(await provider.files.scenes(), OpError)


def test_only_the_current_provider_can_read_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with unlisted_rig() as rig:
        monkeypatch.setenv("HOME", str(rig.repo.parent))
        rig.mark(rig.repo)
        with rig.connected(rig.repo / "docs"), rig.connected(rig.checkout("private")):
            asyncio.run(_exercise(rig))


def test_a_matching_name_cannot_remove_a_files_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with files_rig() as rig:
        monkeypatch.setenv("HOME", str(rig.repo.parent))
        until(rig.serves_files)
        opened = asyncio.run(rig.person().files.open(str(rig.repo)))
        assert not isinstance(opened, OpError), opened
        identity = ClientIdentity(
            kind="app", name="lux-files", friendly="Files", lease_ttl=30.0
        )
        impostor = LuxClient.for_identity(identity)
        scene = RepositoryBrowser.scene_id_for(rig.repo)
        assert isinstance(asyncio.run(impostor.files.scenes()), OpError)
        assert isinstance(asyncio.run(impostor.callback.unregister(scene)), OpError)
        forged = asyncio.run(impostor.callback.register(scene, "forged"))
        assert isinstance(forged, OpError)
        assert isinstance(asyncio.run(impostor.frame.end(scene)), OpError)
        assert isinstance(asyncio.run(impostor.frame.remove(scene)), OpError)
        assert isinstance(asyncio.run(impostor.scene.clear(scene)), OpError)
        assert rig.shows("page:README.md")
