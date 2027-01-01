"""Queue a Music menu callback while its owner's close handler is paused."""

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
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.session_callback import CallbackInvocation
from punt_lux.wire.operations import OpError, SceneShown
from punt_lux.wire.operations.render import FrameSpec, RenderRequest
from tests.live_luxd import running_luxd

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from punt_lux.wire.model.frame_generation import FrameGeneration

pytestmark = pytest.mark.integration

_BLUE = "a" * 32
_GOLD = "b" * 32
_MUSIC = RenderRequest(
    scene_id="music",
    frame=FrameSpec(lifetime="owned", end_action="owner"),
    elements=[{"kind": "text", "id": "song", "content": "Playing"}],
)


@pytest.mark.parametrize("clear_scene", [False, True], ids=["remove", "clear"])
@pytest.mark.parametrize(
    "early", [True, False], ids=["before-removal", "after-removal"]
)
@pytest.mark.parametrize("reverse", [False, True], ids=["first-wins", "second-wins"])
def test_a_menu_click_during_owner_teardown_can_open_the_next_showing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    clear_scene: bool,
    reverse: bool,
    early: bool,
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("LUX_SOCKET", str(tmp_path / "display.sock"))
    state = tmp_path / ".punt-labs/lux"
    state.mkdir(parents=True)
    with running_luxd() as port:
        (state / "hub.port").write_text(str(port))
        asyncio.run(_exercise(clear_scene=clear_scene, reverse=reverse, early=early))


async def _queue_clicks(
    click: Callable[[str, str], None],
    busy: asyncio.Event,
    delivered: asyncio.Event,
    *,
    early: bool,
) -> None:
    if not early:
        click("panel", _BLUE)
        await asyncio.wait_for(busy.wait(), 10)
    click("music", _GOLD)
    click("music", _BLUE)
    if early:
        await asyncio.wait_for(delivered.wait(), 10)


async def _exercise(*, clear_scene: bool, reverse: bool, early: bool) -> None:
    identity = ClientIdentity(
        kind="app", name=f"music-reopen-{int(clear_scene)}-{int(reverse)}"
    )
    owner = identity.connection_id
    sid = SceneId(ConnectionScopedId.compose(owner, "music"))
    busy = asyncio.Event()
    ready = asyncio.Event()
    closing = asyncio.Event()
    release = asyncio.Event()
    removed = asyncio.Event()
    delivered = asyncio.Event()
    outcomes: list[object] = []
    queued: asyncio.Queue[WindowLaunch] = asyncio.Queue()

    async def end(frame: str, generation: FrameGeneration) -> None:
        assert frame == "music" and generation == hub_display.frames.generation_of(sid)
        closing.set()
        await release.wait()
        result = (
            await client.scene.clear(frame)
            if clear_scene
            else await client.frame.remove(frame)
        )
        outcomes.append(result)
        removed.set()

    ends = EndServer(end)
    client = LuxClient.for_identity(identity, timeout=10, ends=ends)

    async def register() -> None:
        for name in ("music", "panel"):
            result = await client.callback.register(name, name.title(), frame_id=name)
            assert not isinstance(result, OpError), result
        ready.set()

    async def enqueue(name: str) -> None:
        if name == "panel":
            # Keep the SDK listener busy until the owner's authenticated
            # removal finishes. The Hub receives both Music clicks now.
            busy.set()
            await removed.wait()
            return
        assert name == "music" and WindowLaunch.current()
        queued.put_nowait(WindowLaunch.current())
        if queued.qsize() == 2:
            delivered.set()

    def click(name: str, room: str) -> None:
        HubInteractionDispatch.dispatch(
            RemoteEventHandlerInvocation(
                element_id=CallbackInvocation(owner, name).menu_id,
                action="menu",
                value={"room": room},
            )
        )

    async def play(launch: WindowLaunch) -> SceneShown | OpError:
        with launch.serving():
            return await client.scene.show(_MUSIC)

    listener = client.listener(
        on_connect=register, on_callback=enqueue, on_event=lambda _topic, _payload: None
    )
    task = asyncio.create_task(listener.listen())
    try:
        await asyncio.wait_for(ready.wait(), 10)
        click("music", _BLUE)
        original = await play(await asyncio.wait_for(queued.get(), 10))
        assert isinstance(original, SceneShown) and original.frame_generation
        HubInteractionDispatch.dispatch(
            RemoteEventHandlerInvocation(
                action="frame_end",
                element_id=sid,
                scene_id=sid,
                value=original.frame_generation.model_dump(),
            )
        )
        await asyncio.wait_for(closing.wait(), 10)
        await _queue_clicks(click, busy, delivered, early=early)
        assert hub_display.frames.has_content(sid)
        release.set()
        await asyncio.wait_for(removed.wait(), 10)
        assert not isinstance(outcomes[0], OpError), outcomes[0]
        assert not hub_display.frames.has_content(sid)
        first = await asyncio.wait_for(queued.get(), 10)
        second = await asyncio.wait_for(queued.get(), 10)
        winner, late, room = (
            (second, first, _BLUE) if reverse else (first, second, _GOLD)
        )
        reopened = await play(winner)
        assert isinstance(reopened, SceneShown), reopened
        current = hub_display.frames.generation_of(sid)
        assert current.boot == original.frame_generation.boot
        assert current.serial == original.frame_generation.serial + 1
        assert hub_display.frames.presentation_for(sid).initial_room == room
        assert isinstance(await play(late), OpError)
        assert hub_display.frames.generation_of(sid) == current
        assert hub_display.frames.presentation_for(sid).initial_room == room
        assert not isinstance(await client.frame.remove("music"), OpError)
        assert isinstance(await play(winner), OpError)
        assert isinstance(await play(late), OpError)
        assert not hub_display.frames.has_content(sid)
    finally:
        release.set()
        listener.stop()
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
