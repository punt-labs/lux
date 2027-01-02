"""A suspended owner close must not remove a replacement using the same name."""

from __future__ import annotations

import asyncio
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
from punt_lux.wire.model.session_callback import CallbackInvocation
from punt_lux.wire.operations import OpError, SceneShown
from punt_lux.wire.operations.render import FrameSpec, RenderRequest
from tests.live_luxd import running_luxd

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.wire.model.frame_generation import FrameGeneration

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    ("operation", "replace"),
    [
        ("remove", False),
        ("clear", False),
        ("remove", True),
        ("clear", True),
        ("clear_all", True),
        ("end", True),
    ],
)
def test_suspended_close_only_removes_its_showing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str, replace: bool
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("LUX_SOCKET", str(tmp_path / "display.sock"))
    state = tmp_path / ".punt-labs/lux"
    state.mkdir(parents=True)
    with running_luxd() as port:
        (state / "hub.port").write_text(str(port))
        asyncio.run(asyncio.wait_for(_exercise(operation, replace=replace), 15))


async def _exercise(operation: str, *, replace: bool) -> None:
    identity = ClientIdentity(kind="app", name=f"owner-close-{operation}-{replace}")
    owner = identity.connection_id
    key = ConnectionScopedId.compose(owner, "music")
    ready, started, resume = asyncio.Event(), asyncio.Event(), asyncio.Event()
    answered, finish = asyncio.Event(), asyncio.Event()
    launches: asyncio.Queue[WindowLaunch] = asyncio.Queue()
    results: list[object] = []

    async def end(frame: str, _generation: FrameGeneration) -> None:
        started.set()
        await resume.wait()
        if operation == "remove":
            results.append(await client.frame.remove(frame))
        elif operation == "clear_all":
            results.append(await client.scene.clear_all())
        elif operation == "end":
            results.append(await client.frame.end(frame))
        else:
            results.append(await client.scene.clear("song"))
        answered.set()
        await finish.wait()

    ends = EndServer(end)
    client = LuxClient.for_identity(identity, ends=ends)

    async def register() -> None:
        result = await client.callback.register("music", "Music", frame_id="music")
        assert not isinstance(result, OpError)
        ready.set()

    async def enqueue(_name: str) -> None:
        launches.put_nowait(WindowLaunch.current())

    async def play() -> FrameGeneration:
        HubInteractionDispatch.dispatch(
            RemoteEventHandlerInvocation(
                action="menu",
                element_id=CallbackInvocation(owner, "music").menu_id,
                value={"room": "a" * 32},
            )
        )
        launch = await launches.get()
        with launch.serving():
            shown = await client.scene.show(
                RenderRequest(
                    scene_id="song",
                    frame=FrameSpec(
                        frame_id="music", lifetime="owned", end_action="owner"
                    ),
                    elements=[{"kind": "text", "id": "song", "content": "Playing"}],
                )
            )
        assert isinstance(shown, SceneShown) and shown.frame_generation, shown
        return shown.frame_generation

    listener = client.listener(
        on_connect=register, on_callback=enqueue, on_event=lambda _topic, _payload: None
    )
    task = asyncio.create_task(listener.listen())
    try:
        await ready.wait()
        old = await play()
        assert not isinstance(await client.frame.end("music"), OpError)
        await started.wait()
        current = old
        if replace:
            assert not isinstance(await client.frame.remove("music"), OpError)
            current = await play()
            assert current.supersedes(old)
        resume.set()
        await answered.wait()
        if not replace:
            assert not isinstance(results[0], OpError), results
            assert not hub_display.frames.has_content(key)
            return
        assert hub_display.frames.has_content(key), results
        assert hub_display.frames.generation_of(key) == current
        assert isinstance(results[0], OpError) and results[0].code == "not_found"
        # Exercise the replacement grant before handler completion. This isolates
        # credential loss caused by the REST reply from later end bookkeeping.
        assert not isinstance(await client.frame.remove("music"), OpError)
        assert not hub_display.frames.has_content(key)
    finally:
        resume.set()
        finish.set()
        listener.stop()
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
