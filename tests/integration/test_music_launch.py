"""A connected app launches in the Room of its menu click."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from typing import TYPE_CHECKING

import pytest

from punt_lux.client.facade import LuxClient
from punt_lux.client.window_launch import WindowLaunch
from punt_lux.hub import hub_display
from punt_lux.hub.hub_interaction_dispatch import HubInteractionDispatch
from punt_lux.wire.model import RemoteEventHandlerInvocation
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.session_callback import CallbackInvocation
from punt_lux.wire.operations import OpError
from punt_lux.wire.operations.render import RenderRequest
from tests.live_luxd import running_luxd

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.integration


def test_music_callback_is_scoped_to_one_show(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    state = tmp_path / ".punt-labs/lux"
    state.mkdir(parents=True)
    with running_luxd() as port:
        (state / "hub.port").write_text(str(port))
        asyncio.run(_launch())


async def _launch() -> None:
    identity = ClientIdentity(kind="app", name="music-test", friendly="Player")
    client = LuxClient.for_identity(identity, timeout=10)
    registered = asyncio.Event()
    shown = asyncio.Event()

    async def register() -> None:
        result = await client.callback.register("music", "Music", frame_id="music")
        assert not isinstance(result, OpError)
        registered.set()

    async def play(command: str) -> None:
        assert command == "music"
        assert WindowLaunch.current()
        request = RenderRequest(
            scene_id="music",
            elements=[{"kind": "text", "id": "song", "content": "Play"}],
        )
        result = await client.scene.show(request)
        assert not isinstance(result, OpError), result
        refreshed = await client.scene.show(request.model_copy(update={"title": "Now"}))
        assert not isinstance(refreshed, OpError), refreshed
        shown.set()

    def ignore(_topic: str, _payload: object) -> None:
        """This listener subscribes only to callbacks."""

    listener = client.listener(on_callback=play, on_event=ignore, on_connect=register)
    task = asyncio.create_task(listener.listen())
    try:
        await asyncio.wait_for(registered.wait(), 30)
        assert not WindowLaunch.current()
        # The Display knows the registered leaf. An unplaced app cannot list menus.
        leaf = CallbackInvocation(identity.connection_id, "music").menu_id
        event = RemoteEventHandlerInvocation(
            element_id=leaf, action="menu", value={"room": "a" * 32}
        )
        HubInteractionDispatch.dispatch(event)
        await asyncio.wait_for(shown.wait(), 30)
        assert not WindowLaunch.current()
        (sid,) = (s for s in hub_display.live_scene_ids() if str(s).endswith("music"))
        frame = hub_display.frames.presentation_for(sid)
        assert frame.initial_room == "a" * 32
        assert frame.launch_seat
        assert frame.title == "Now"
    finally:
        listener.stop()
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
