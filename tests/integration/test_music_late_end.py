"""Deliver the old close between a private Hub's reply and SDK bookkeeping."""

from __future__ import annotations

import asyncio
import threading
from contextlib import suppress
from typing import TYPE_CHECKING

import pytest

from punt_lux.client.end_server import EndServer
from punt_lux.client.facade import LuxClient
from punt_lux.client.window_launch import WindowLaunch
from punt_lux.hub import hub_display
from punt_lux.hub.hub_interaction_dispatch import HubInteractionDispatch
from punt_lux.wire.model import RemoteEventHandlerInvocation
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.session_callback import CallbackInvocation
from punt_lux.wire.operations import OpError, SceneShown
from punt_lux.wire.operations.render import FrameSpec, RenderRequest
from tests.live_luxd import running_luxd

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.wire.model.frame_generation import FrameGeneration

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("owed", [False, True], ids=["relay", "handshake"])
@pytest.mark.parametrize("noted", [False, True], ids=["pending", "confirmed"])
def test_late_close_preserves_the_new_music_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, owed: bool, noted: bool
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("LUX_SOCKET", str(tmp_path / "display.sock"))
    state = tmp_path / ".punt-labs/lux"
    state.mkdir(parents=True)
    with running_luxd() as port:
        (state / "hub.port").write_text(str(port))
        asyncio.run(_exercise(monkeypatch, owed=owed, noted=noted))


async def _exercise(
    monkeypatch: pytest.MonkeyPatch, *, owed: bool, noted: bool
) -> None:
    identity = ClientIdentity(kind="app", name=f"late-music-{int(owed)}")
    owner = identity.connection_id
    sid = SceneId(ConnectionScopedId.compose(owner, "music"))
    ready = asyncio.Event()
    launches: asyncio.Queue[WindowLaunch] = asyncio.Queue()
    removals: list[object] = []

    async def end(frame: str, _generation: FrameGeneration) -> None:
        removals.append(await client.frame.remove(frame))

    ends = EndServer(end)
    client = LuxClient.for_identity(identity, ends=ends)

    async def register() -> None:
        result = await client.callback.register("music", "Music", frame_id="music")
        assert not isinstance(result, OpError)
        ready.set()

    async def enqueue(_name: str) -> None:
        launches.put_nowait(WindowLaunch.current())

    async def play(room: str) -> SceneShown | OpError:
        HubInteractionDispatch.dispatch(
            RemoteEventHandlerInvocation(
                action="menu",
                element_id=CallbackInvocation(owner, "music").menu_id,
                value={"room": room},
            )
        )
        launch = await asyncio.wait_for(launches.get(), 10)
        with launch.serving():
            return await client.scene.show(
                RenderRequest(
                    scene_id="music",
                    frame=FrameSpec(lifetime="owned", end_action="owner"),
                    elements=[{"kind": "text", "id": "song", "content": "Playing"}],
                )
            )

    listener = client.listener(
        on_connect=register, on_callback=enqueue, on_event=lambda _topic, _payload: None
    )
    task = asyncio.create_task(listener.listen())
    accepted = asyncio.Event()
    release = threading.Event()
    loop = asyncio.get_running_loop()
    note = EndServer.note_shown

    def pause(server: EndServer, request: object, result: object) -> None:
        loop.call_soon_threadsafe(accepted.set)
        assert release.wait(10)
        note(server, request, result)

    try:
        await asyncio.wait_for(ready.wait(), 10)
        first = await play("a" * 32)
        assert isinstance(first, SceneShown) and first.frame_generation
        old = first.frame_generation
        assert not isinstance(await client.frame.remove("music"), OpError)
        monkeypatch.setattr(EndServer, "note_shown", pause)
        replacement = asyncio.create_task(play("b" * 32))
        await asyncio.wait_for(accepted.wait(), 10)
        current = hub_display.frames.generation_of(sid)
        assert current.supersedes(old)
        if noted:
            release.set()
            assert isinstance(await replacement, SceneShown)
        payload = {"frame_id": "music", "generation": old.model_dump()}
        close = asyncio.create_task(
            ends.handle("music", old)
            if owed
            else ends.serve_request("frame", "end", payload)
        )
        await asyncio.sleep(0)  # Run the close through its first suspension.
        release.set()
        assert isinstance(await replacement, SceneShown)
        assert await asyncio.wait_for(close, 10) == (True if owed else {})
        assert hub_display.frames.has_content(sid), removals
        assert not removals
        update = await client.scene.show(
            RenderRequest(
                scene_id="music",
                frame=FrameSpec(lifetime="owned", end_action="owner"),
                elements=[{"kind": "text", "id": "song", "content": "Next track"}],
            )
        )
        assert isinstance(update, SceneShown), update
        assert hub_display.frames.generation_of(sid) == current
        assert not isinstance(await client.frame.remove("music"), OpError)
    finally:
        release.set()
        listener.stop()
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
