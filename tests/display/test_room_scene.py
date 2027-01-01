"""A Room snapshot reads only a prepared screen from the terminal's own Hub."""

from __future__ import annotations

from time import monotonic
from unittest.mock import patch

import pytest
from imgui_bundle import imgui

from punt_lux.display.handoff import Handoff
from punt_lux.display.replica import PopupLedger, SceneReplica
from punt_lux.display.room_scene import RoomScene
from punt_lux.display.settings.split_positions import SplitPositions
from punt_lux.display.settings.store import SettingsStore
from punt_lux.display.terminal.remote_pools import RemotePools
from punt_lux.display.terminal.view import TerminalView
from punt_lux.display.texture_cache import TextureCache
from punt_lux.terminal.output import SessionSnapshot
from punt_lux.terminal.snapshot import snapshot_version
from punt_lux.terminal.snapshot_encoding import SnapshotEncoding
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.stream.frames import Frame, FrameKind

_BLUE = HubScopedKey(HubId("blue.test", 1), "shell")
_GOLD = HubScopedKey(HubId("gold.test", 2), "shell")


def _paint(pools: RemotePools) -> None:
    scene = RoomScene(_BLUE.hub, pools, TextureCache(), SplitPositions(SettingsStore()))
    replicas = SceneReplica(popups=PopupLedger(), on_scene_replaced=lambda _ids: None)
    message = SceneMessage(
        id="scene",
        frame_id="frame",
        elements=[TerminalElement(id="term", session=_BLUE.local, height=90)],
    )
    replicas.handle_framed_scene(message, 1, _BLUE.hub)
    previous = imgui.get_current_context()
    context = imgui.create_context()
    imgui.set_current_context(context)
    try:
        io = imgui.get_io()
        io.set_ini_filename(None)
        io.display_size = imgui.ImVec2(640, 480)
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
        imgui.new_frame()
        imgui.set_next_window_size(imgui.ImVec2(320, 240))
        imgui.begin("Blue")
        try:
            scene.paint(message, replicas)
        finally:
            imgui.end()
            imgui.render()
    finally:
        imgui.destroy_context(context)
        imgui.set_current_context(previous)


def _prepare(pools: RemotePools, key: HubScopedKey, *, ended: bool = False) -> None:
    session = pools.get(key)
    data = key.hub.hostname.encode()
    snapshot = SessionSnapshot(
        key.local, len(data), 80, 24, snapshot_version(), data, SnapshotEncoding.VT
    )
    session.begin({**snapshot.to_dict(), "channel": 1, "ended": ended})
    session.receive(Frame(1, FrameKind.SNAPSHOT, data))
    assert session.is_attached is not ended


@pytest.mark.parametrize(
    "state", ["no-pool", "no-session", "connecting", "disconnected"]
)
def test_unavailable_replica_never_creates_or_borrows_a_screen(state: str) -> None:
    handoff = Handoff.detached()
    pools = RemotePools(handoff)
    try:
        pools.wear("dark")
        _prepare(pools, _GOLD)
        if state == "no-session":
            pools.of(_BLUE.hub)
        elif state == "connecting":
            pools.get(_BLUE)
        elif state == "disconnected":
            _prepare(pools, _BLUE)
            pools.existing(_BLUE).disconnected("private reason")
        handoff.outbox.drain()
        with (
            patch.object(
                imgui, "text_unformatted", wraps=imgui.text_unformatted
            ) as text,
            patch.object(TerminalView, "paint_snapshot") as paint,
        ):
            _paint(pools)
            text.assert_called_once_with("Terminal unavailable")
            paint.assert_not_called()
        if state in {"no-pool", "no-session"}:
            with pytest.raises(KeyError):
                pools.existing(_BLUE)
        if state == "no-pool":
            assert _BLUE.hub not in pools._pools
        assert not pools.existing(_GOLD).pins_frame_rate(monotonic())
        assert not handoff.outbox.drain()
    finally:
        pools.close()


@pytest.mark.parametrize("ended", [False, True], ids=["ready", "exited"])
def test_prepared_replica_paints_only_its_own_screen_without_wake(ended: bool) -> None:
    handoff = Handoff.detached()
    pools = RemotePools(handoff)
    try:
        _prepare(pools, _GOLD)
        _prepare(pools, _BLUE, ended=ended)
        handoff.outbox.drain()
        with (
            patch.object(
                imgui, "text_unformatted", wraps=imgui.text_unformatted
            ) as text,
            patch.object(TerminalView, "paint_snapshot", autospec=True) as paint,
        ):
            _paint(pools)
            paint.assert_called_once_with(pools.existing(_BLUE).view)
            text.assert_not_called()
        assert not pools.existing(_BLUE).pins_frame_rate(monotonic())
        assert not handoff.outbox.drain()
    finally:
        pools.close()
