"""A connected app launches in the Room of its menu click."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from typing import TYPE_CHECKING

import pytest

from punt_lux.client.end_server import EndServer
from punt_lux.client.facade import LuxClient
from punt_lux.client.window_launch import WindowLaunch
from punt_lux.hub import hub, hub_display
from punt_lux.hub.hub_interaction_dispatch import HubInteractionDispatch
from punt_lux.wire.model import RemoteEventHandlerInvocation
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.button import ButtonElement
from punt_lux.wire.model.ids import ElementId, SceneId, Topic
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.session_callback import CallbackInvocation
from punt_lux.wire.operations import OpError, UpdateRequest
from punt_lux.wire.operations.inspect_scope import HUB_ONLY
from punt_lux.wire.operations.render import FrameSpec, RenderRequest
from tests.live_luxd import running_luxd, until

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.integration

_PLAYER = ClientIdentity(kind="app", name="music-test", friendly="Player")
_PANEL = ClientIdentity(kind="applet", name="lux · vox · #2a · vox-panel")


@pytest.mark.parametrize(
    "identities",
    [(_PLAYER,), (_PANEL,), (_PLAYER, _PANEL)],
    ids=["music", "panel", "same-topics-and-local-ids"],
)
def test_music_callback_is_scoped_to_one_show(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    identities: tuple[ClientIdentity, ...],
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    state = tmp_path / ".punt-labs/lux"
    state.mkdir(parents=True)
    with running_luxd() as port:
        (state / "hub.port").write_text(str(port))
        asyncio.run(_launch_together(identities))
        until(lambda: all(not hub.topics_for(who.connection_id) for who in identities))


async def _launch_together(identities: tuple[ClientIdentity, ...]) -> None:
    ready = asyncio.Barrier(len(identities))
    async with asyncio.TaskGroup() as group:
        for identity in identities:
            group.create_task(_launch(identity, ready))


def _place(sid: SceneId, room: str, serial: int, *, dock: bool = False) -> None:
    frame = hub_display.frames.presentation_for(sid).frame_id
    placed = RoomPlacement(
        generation=hub_display.frames.generation_of(frame),
        room=room,
        layout_id="1" * 32,
        serial=serial,
        minimized=dock,
    )
    HubInteractionDispatch.dispatch(placed.event(frame, sid, ""))
    assert hub_display.rooms.frame_room(frame) == (None if dock else room)


def _press(sid: SceneId, button: str = "play", *, dial: str = "") -> None:
    HubInteractionDispatch.dispatch(
        RemoteEventHandlerInvocation(
            scene_id=sid,
            element_id=button,
            action="button_clicked",
            event_kind="button_clicked",
            value=True,
            received_on=dial,
        )
    )


async def _patch(client: LuxClient, sid: SceneId, label: str) -> None:
    request = UpdateRequest.parse([{"id": "play", "set": {"label": label}}])
    result = await client.scene.update("music", request)
    assert not isinstance(result, OpError), result
    button = hub_display.resolve(sid, ElementId("play"))
    assert isinstance(button, ButtonElement) and button.label == label


async def _launch(identity: ClientIdentity, ready: asyncio.Barrier) -> None:
    ends = EndServer(lambda _frame, _generation: None)
    client = LuxClient.for_identity(identity, timeout=10, ends=ends)
    registered = asyncio.Event()
    shown = asyncio.Event()
    events: asyncio.Queue[tuple[str, object]] = asyncio.Queue()

    async def register() -> None:
        for name in ("music", "panel"):
            result = await client.callback.register(name, name.title(), frame_id=name)
            assert not isinstance(result, OpError)
        registered.set()

    async def play(command: str) -> None:
        assert command in ("music", "panel")
        assert WindowLaunch.current()
        request = RenderRequest(
            scene_id=command,
            frame=FrameSpec(lifetime="owned", end_action="owner"),
            elements=[
                {
                    "kind": "button",
                    "id": "play",
                    "label": "Play",
                    "publish": {
                        "topic": "music.play",
                        "payload": {"album_id": f"{identity.kind}/{command}"},
                    },
                },
                {
                    "kind": "button",
                    "id": "fake",
                    "label": "Wrong scene",
                    "publish": {
                        "topic": "music.play",
                        "payload": {"scene_id": "panel"},
                    },
                },
                {
                    "kind": "button",
                    "id": "stop",
                    "label": "Stop",
                    "publish": {"topic": "music.stop"},
                },
            ],
        )
        # Music and the panel build fresh REST clients sharing one owner.
        publisher = LuxClient.for_identity(identity, ends=ends)
        result = await publisher.scene.show(request)
        assert not isinstance(result, OpError), result
        assert not result.patch_key
        refreshed = await client.scene.show(request.model_copy(update={"title": "Now"}))
        assert not isinstance(refreshed, OpError), refreshed
        shown.set()

    def receive(topic: str, payload: object) -> None:
        events.put_nowait((topic, payload))

    listener = client.listener(on_callback=play, on_event=receive, on_connect=register)
    listener.subscribe("music.play", "music.stop")
    task = asyncio.create_task(listener.listen())
    try:
        await asyncio.wait_for(registered.wait(), 30)
        assert not WindowLaunch.current()
        # The Display knows the registered leaf. An unplaced app cannot list menus.
        owner = identity.connection_id
        blue, gold = "a" * 32, "b" * 32
        for name, room in (("music", blue), ("panel", gold)):
            shown.clear()
            leaf = CallbackInvocation(owner, name).menu_id
            HubInteractionDispatch.dispatch(
                RemoteEventHandlerInvocation(
                    element_id=leaf, action="menu", value={"room": room}
                )
            )
            await asyncio.wait_for(shown.wait(), 30)
            assert not WindowLaunch.current()
            sid = SceneId(ConnectionScopedId.compose(owner, name))
            frame = hub_display.frames.presentation_for(sid)
            assert frame.initial_room == room
            assert frame.launch_seat
            assert frame.title == "Now"
            _place(sid, room, 1)

        # Both listeners have the same local scene IDs, element IDs and topics.
        # Each must hear only its own album IDs, even while both are playing.
        await asyncio.wait_for(ready.wait(), 10)
        music = SceneId(ConnectionScopedId.compose(owner, "music"))
        panel = SceneId(ConnectionScopedId.compose(owner, "panel"))
        assert hub.publish(owner, Topic("music.play"), {"scene_id": "music"}) == 0
        _press(music, "fake")  # a real button cannot borrow the other window
        _press(music, dial="retired")
        _press(music)
        assert await asyncio.wait_for(events.get(), 5) == (
            "music.play",
            {"album_id": f"{identity.kind}/music"},
        )
        _place(music, gold, 2)
        await _patch(LuxClient.for_identity(identity, ends=ends), music, "Pause")
        assert hub_display.rooms.frame_room(music) == gold
        unrelated = LuxClient.for_identity(identity)
        changed = UpdateRequest.parse([{"id": "play", "set": {"label": "Wrong"}}])
        assert isinstance(await unrelated.scene.update("music", changed), OpError)
        assert isinstance(await client.scene.inspect("panel", HUB_ONLY), OpError)
        _press(music, "stop")
        assert await asyncio.wait_for(events.get(), 5) == ("music.stop", {})
        _place(music, gold, 3, dock=True)
        await _patch(client, music, "Resume")
        assert hub_display.rooms.frame_room(music) is None
        _press(music)
        _press(panel)
        assert await asyncio.wait_for(events.get(), 5) == (
            "music.play",
            {"album_id": f"{identity.kind}/panel"},
        )
        _place(music, blue, 4)
        _press(music)
        assert await asyncio.wait_for(events.get(), 5) == (
            "music.play",
            {"album_id": f"{identity.kind}/music"},
        )
        status = await client.session.room()
        assert not isinstance(status, OpError) and status.room_id is None
        assert isinstance(await client.scene.ls(), OpError)
        assert not isinstance(await client.scene.clear("panel"), OpError)
        assert not isinstance(await client.frame.remove("music"), OpError)
    finally:
        listener.stop()
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
