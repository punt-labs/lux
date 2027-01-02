"""Exercise the launcher's patch authority through the private SDK and REST doors."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress
from typing import TYPE_CHECKING

import httpx2
import pytest

from punt_lux.client.facade import LuxClient
from punt_lux.client.window_launch import WindowLaunch
from punt_lux.hub import hub_clients, hub_display
from punt_lux.hub.hub_interaction_dispatch import HubInteractionDispatch
from punt_lux.wire.model import RemoteEventHandlerInvocation
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.identity_headers import ClientHeaders
from punt_lux.wire.model.ids import ElementId, SceneId
from punt_lux.wire.model.session_callback import CallbackInvocation
from punt_lux.wire.operations import OpError, RenderRequest, SceneShown, UpdateRequest
from punt_lux.wire.operations.render import FrameSpec
from tests.live_luxd import running_luxd, until

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Iterator
    from pathlib import Path

pytestmark = pytest.mark.integration

_SERVICE = ClientIdentity(kind="app", name="private-player")
_ROOM = "a" * 32


@pytest.fixture
def endpoint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    monkeypatch.setenv("HOME", str(tmp_path))
    state = tmp_path / ".punt-labs/lux"
    state.mkdir(parents=True)
    with running_luxd() as port:
        (state / "hub.port").write_text(str(port))
        yield f"http://127.0.0.1:{port}"


def _show(name: str) -> RenderRequest:
    return RenderRequest(
        scene_id=name,
        elements=[{"kind": "text", "id": "song", "content": "Waiting"}],
        frame=FrameSpec(lifetime="owned", end_action="owner")
        if name.startswith("files-")
        else None,
    )


def _change(key: str = "") -> UpdateRequest:
    request = UpdateRequest.parse([{"id": "song", "set": {"content": "Playing"}}])
    assert isinstance(request, UpdateRequest)
    return request.model_copy(update={"patch_key": key})


def _song(who: ClientIdentity, name: str) -> str:
    scene = SceneId(ConnectionScopedId.compose(who.connection_id, name))
    song = hub_display.resolve(scene, ElementId("song"))
    assert isinstance(song, TextElement)
    return song.content


@asynccontextmanager
async def _listening(
    who: ClientIdentity,
    http: httpx2.AsyncClient,
    *,
    files: bool = False,
) -> AsyncGenerator[asyncio.Queue[SceneShown]]:
    client = LuxClient.for_identity(who, timeout=5)
    ready = asyncio.Event()
    replies: asyncio.Queue[SceneShown] = asyncio.Queue()

    async def register() -> None:
        owner = LuxClient.for_identity(who, provider=listener)
        for name in (
            ("files-abcdef123456",)
            if files
            else ("music", "panel", "files-abcdef123456")
        ):
            result = await owner.callback.register(name, name, frame_id=name)
            assert not isinstance(result, OpError), result
        ready.set()

    async def open_window(name: str) -> None:
        headers = WindowLaunch.current().headers(ClientHeaders.to_wire(who))
        if files:
            headers["X-Lux-Files-Session"] = listener.files_session
        reply = await http.put(
            f"/scenes/{name}", headers=headers, json=_show(name).model_dump()
        )
        reply.raise_for_status()
        replies.put_nowait(SceneShown.model_validate(reply.json()))

    listener = client.listener(
        on_connect=register,
        on_callback=open_window,
        on_event=lambda _topic, _payload: None,
    )
    if files:
        listener.maintain_files()
    task = asyncio.create_task(listener.listen())
    try:
        await asyncio.wait_for(ready.wait(), 10)
        yield replies
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


async def _click(
    who: ClientIdentity, name: str, replies: asyncio.Queue[SceneShown]
) -> SceneShown:
    leaf = CallbackInvocation(who.connection_id, name).menu_id
    HubInteractionDispatch.dispatch(
        RemoteEventHandlerInvocation(
            element_id=leaf, action="menu", value={"room": _ROOM}
        )
    )
    return await asyncio.wait_for(replies.get(), 10)


async def _exercise(endpoint: str) -> None:
    copy = LuxClient.for_identity(_SERVICE)
    async with httpx2.AsyncClient(base_url=endpoint) as http:
        async with _listening(_SERVICE, http) as replies:
            original = await _click(_SERVICE, "music", replies)
            key = original.patch_key
            assert key and key not in repr(original) and key not in repr(_change(key))
            panel = await _click(_SERVICE, "panel", replies)
            assert panel.patch_key and panel.patch_key != key
            for forged in ("", "forged", "é", panel.patch_key):
                denied = await copy.scene.update("music", _change(forged))
                assert isinstance(denied, OpError) and denied.code == "not_found"
            assert _song(_SERVICE, "music") == "Waiting"
            assert isinstance(await copy.scene.update("panel", _change(key)), OpError)
            assert _song(_SERVICE, "panel") == "Waiting"
            assert not isinstance(
                await copy.scene.update("music", _change(key)), OpError
            )
            assert _song(_SERVICE, "music") == "Playing"
            assert isinstance(await copy.scene.ls(), OpError)
            # A matching name alone cannot replace or destroy a launched window.
            refreshed = await http.put(
                "/scenes/music",
                headers=ClientHeaders.to_wire(_SERVICE),
                json=_show("music").model_dump(),
            )
            assert refreshed.status_code == 409 and "patch_key" not in refreshed.json()
            assert isinstance(await copy.scene.clear("music"), OpError)
            assert isinstance(await copy.scene.clear_all(), OpError)
            assert isinstance(await copy.frame.remove("music"), OpError)
            assert isinstance(await copy.frame.end("music"), OpError)
            assert _song(_SERVICE, "music") == "Playing"
            assert isinstance(await copy.scene.update("music", _change()), OpError)
            removed = await http.post(
                "/display/frames/music/remove",
                headers=ClientHeaders.to_wire(_SERVICE) | {"X-Lux-Window-Key": key},
            )
            removed.raise_for_status()
            assert isinstance(await copy.scene.update("music", _change(key)), OpError)
            replacement = await _click(_SERVICE, "music", replies)
            assert replacement.frame_generation != original.frame_generation
            assert replacement.patch_key and replacement.patch_key != key
            assert isinstance(await copy.scene.update("music", _change(key)), OpError)
            assert _song(_SERVICE, "music") == "Waiting"
        await asyncio.to_thread(until, lambda: not _connected())
        stale = _change(replacement.patch_key)
        assert isinstance(await copy.scene.update("music", stale), OpError)
        async with _listening(_SERVICE, http) as fresh:
            assert isinstance(await copy.scene.update("music", stale), OpError)
            assert _song(_SERVICE, "music") == "Waiting"
            launched = await _click(_SERVICE, "music", fresh)
            assert launched.patch_key and launched.patch_key != replacement.patch_key
            assert isinstance(await copy.scene.update("music", stale), OpError)
            result = await copy.scene.update("music", _change(launched.patch_key))
            assert isinstance(result, SceneShown)
            assert _song(_SERVICE, "music") == "Playing"


def _connected() -> bool:
    session = hub_clients.session_of(_SERVICE.connection_id)
    return session is not None and session.listener is not None


def test_patch_is_bound_to_the_scene_showing_and_listener(endpoint: str) -> None:
    asyncio.run(_exercise(endpoint))


def test_a_live_listener_replacement_invalidates_the_previous_key(
    endpoint: str,
) -> None:
    async def exercise() -> None:
        client = LuxClient.for_identity(_SERVICE)
        async with (
            httpx2.AsyncClient(base_url=endpoint) as http,
            _listening(_SERVICE, http) as first,
        ):
            shown = await _click(_SERVICE, "music", first)
            stale = _change(shown.patch_key)
            async with _listening(_SERVICE, http) as second:
                assert isinstance(await client.scene.update("music", stale), OpError)
                assert _song(_SERVICE, "music") == "Waiting"
                fresh = await _click(_SERVICE, "music", second)
                assert fresh.frame_generation == shown.frame_generation
                assert fresh.patch_key and fresh.patch_key != shown.patch_key
                result = await client.scene.update("music", _change(fresh.patch_key))
                assert isinstance(result, SceneShown)

    asyncio.run(exercise())


def test_ordinary_client_launch_does_not_grant_patches(endpoint: str) -> None:
    async def exercise() -> None:
        who = ClientIdentity(kind="cli", name="ordinary")
        async with (
            httpx2.AsyncClient(base_url=endpoint) as http,
            _listening(who, http) as replies,
        ):
            shown = await _click(who, "music", replies)
            assert not shown.patch_key
            client = LuxClient.for_identity(who)
            assert isinstance(await client.scene.update("music", _change()), OpError)
            assert _song(who, "music") == "Waiting"

    asyncio.run(exercise())


def test_replacing_the_files_listener_cannot_convert_a_kept_files_frame(
    endpoint: str,
) -> None:
    async def exercise() -> None:
        name = "files-abcdef123456"
        async with httpx2.AsyncClient(base_url=endpoint) as http:
            async with _listening(_SERVICE, http, files=True) as first:
                original = await _click(_SERVICE, name, first)
                assert not original.patch_key
            await asyncio.to_thread(until, lambda: not _connected())
            async with _listening(_SERVICE, http) as next_socket:
                again = await _click(_SERVICE, name, next_socket)
                assert again.frame_generation == original.frame_generation
                assert not again.patch_key

    asyncio.run(exercise())
