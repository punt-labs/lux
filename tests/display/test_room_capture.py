"""Exercise the real GL swap callback in a private display on Linux or macOS CI."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from punt_lux.display.framebuffer_capture import ScreenReadError
from punt_lux.display.handoff import Handoff
from punt_lux.display.images.extent import Extent
from punt_lux.display.images.picture_view import PictureView
from punt_lux.display.render_loop import RenderLoop
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.display.settings.split_positions import SplitPositions
from punt_lux.display.settings.store import SettingsStore
from punt_lux.display.terminal.remote_pools import RemotePools
from punt_lux.display.texture_cache import TextureCache
from punt_lux.display.tiling.tile_action import SwitchRoom, TileAction
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey


def test_capture_keeps_zoom_without_mutating_the_original_view() -> None:
    state = WidgetState(TableStates())
    view = PictureView()
    view.show("source", Extent(100, 100), Extent(50, 50))
    view.zoom_about_middle(4)
    key = "image" + state.PICTURE_VIEW_SUFFIX
    state.set(key, view)
    snapshot = state.for_capture()
    copied = snapshot.get(key)
    assert copied.zoom == view.zoom and copied is not view
    copied.fit()
    assert not view.is_fitted


def test_capture_divider_tracks_settings_without_writing_them() -> None:
    positions = SplitPositions(SettingsStore())
    positions.keep("report", "split", 0.6)
    temporary = positions.for_capture()
    assert temporary.ratio("report", "split", 0.5) == 0.6
    temporary.keep("report", "split", 0.4)
    assert positions.ratio("report", "split", 0.5) == 0.6


def test_room_windows_follow_layout_without_visiting_or_reviving_docked_frames() -> (
    None
):
    loop = RenderLoop(handoff=Handoff.detached())
    layout = loop._tiles._layout
    layout.set_tiling(on=True)
    region = Rect(0, 0, 900, 600)
    keys: list[HubScopedKey] = []
    for i in range(4):
        hub = HubId(f"host-{i}.test", i + 1)
        msg = SceneMessage(
            id="s", frame_id="f", elements=[TextElement(id="t", content=str(i))]
        )
        loop.scenes.handle_framed_scene(msg, i + 1, hub)
        keys.append(HubScopedKey(hub, "f"))
        layout.sync(keys, region)
    layout.select(keys[2])
    layout.apply(TileAction.TOGGLE_FLOAT)
    layout.select(keys[3])
    layout.apply(TileAction.DOCK_FRAME)
    room = layout.rooms.current
    layout.apply(SwitchRoom(2))
    capture = loop._queries._screenshots._capture
    expected = layout.snapshot()
    projector = loop._tiles.room_projection(
        RemotePools(Handoff.detached()), SplitPositions(SettingsStore())
    )
    assert [frame.hub for frame, _ in projector._windows(room)] == [
        key.hub for key in keys[:3]
    ]
    assert expected == layout.snapshot()
    layout.apply(SwitchRoom(1))
    layout.select(keys[0])
    layout.apply(TileAction.TOGGLE_FULLSCREEN)
    layout.apply(SwitchRoom(2))
    assert [(frame.hub, rect) for frame, rect in projector._windows(room)] == [
        (keys[0].hub, region)
    ]
    assert layout.rooms.current.number == 2
    with pytest.raises(ScreenReadError):
        capture("unknown")


def test_stacks_keep_their_headings_and_separate_widget_ids() -> None:
    loop = RenderLoop(handoff=Handoff.detached())
    for name in ("first", "second"):
        msg = SceneMessage(
            id=name,
            frame_id="stack",
            frame_layout="stack",
            title=name,
            elements=[TextElement(id="same", content=name)],
        )
        loop.scenes.handle_framed_scene(msg, 1)
    (frame,) = loop.scenes.all_frames()
    projector = loop._tiles.room_projection(
        RemotePools(Handoff.detached()), SplitPositions(SettingsStore())
    )
    with (
        patch("punt_lux.display.room_capture.imgui") as ui,
        patch("punt_lux.display.room_capture.RoomScene"),
    ):
        projector._body(frame, TextureCache())
    assert ui.collapsing_header.call_count == ui.pop_id.call_count == 2
    assert [call.args[0] for call in ui.push_id.call_args_list] == ["first", "second"]


@pytest.mark.e2e
@pytest.mark.gui
def test_private_room_capture(tmp_path: Path) -> None:
    """Never inherit a desktop display, application socket, or settings directory."""
    command = [sys.executable, "-m", "tests.display.room_capture_demo"]
    env = {
        "HOME": str(tmp_path),
        "TMPDIR": str(tmp_path),
        "XDG_RUNTIME_DIR": str(tmp_path),
        "LUX_SOCKET": str(tmp_path / "private.sock"),
        "PATH": "/usr/bin:/bin",
        "PYTHONPATH": str(Path(__file__).resolve().parents[2]),
    }
    if sys.platform == "linux":
        env["LIBGL_ALWAYS_SOFTWARE"] = "1"
        command[:0] = ["xvfb-run", "-a", "-s", "-screen 0 1280x800x24 -nolisten tcp"]
    elif (
        sys.platform != "darwin"
        or os.getenv("GITHUB_ACTIONS") != "true"
        or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"
    ):
        pytest.fail("Room capture requires Linux Xvfb or a private macOS CI runner")
    else:
        env["RUNNER_ENVIRONMENT"] = "github-hosted"
    subprocess.run(command, env=env, cwd=tmp_path, check=True, timeout=60)
