"""A tile toggled to floating opens between the menu bar and the Room bar.

The pass runs through ``TiledFrames`` with real ImGui frames, as the render loop
runs it, so the rect read back is the one ImGui settled on.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from imgui_bundle import imgui

from punt_lux.display.content_fits import ContentFits
from punt_lux.display.dock_bar import DockBar
from punt_lux.display.replica import Frame, PopupLedger, SceneReplica
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.tiled_frames import TiledFrames
from punt_lux.display.tiling.tile_action import TileAction
from punt_lux.wire.model import SceneMessage, TextElement
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

_DISPLAY = (1200.0, 800.0)
_CONTENT = (300.0, 450.0)
_NAMES = tuple(f"f{n}" for n in range(12))


@pytest.fixture(autouse=True)
def context() -> Iterator[None]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(*_DISPLAY)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    yield
    imgui.destroy_context()


def _open_frames() -> tuple[TiledFrames, SceneReplica]:
    scenes = SceneReplica(popups=PopupLedger(), on_scene_replaced=lambda _ids: None)
    for name in _NAMES:
        msg = SceneMessage(
            id=f"s-{name}",
            elements=[TextElement(id=f"t-{name}", content="x")],
            frame_id=name,
        )
        scenes.handle_framed_scene(msg, owner_fd=1, hub=HubId.stub())
    return TiledFrames(scenes, lambda _event: None, ContentFits()), scenes


def _paint(tiles: TiledFrames, frames: list[Frame], passes: int = 8) -> dict[str, Rect]:
    """Run render passes and return each frame's rect in the last one."""
    rects: dict[str, Rect] = {}
    for _ in range(passes):
        imgui.new_frame()
        if imgui.begin_main_menu_bar():
            imgui.end_main_menu_bar()
        placement = tiles.begin_pass(frames, imgui, theme=LuxTheme.dark())
        for frame in frames:
            placement.place(frame, imgui, frame.frame_id)
            imgui.begin(frame.frame_id)
            placement.keep_fitted(frame, imgui)
            tiles.painted(frame, imgui, is_open=True)
            imgui.dummy(imgui.ImVec2(*_CONTENT))
            pos, size = imgui.get_window_pos(), imgui.get_window_size()
            rects[frame.frame_id] = Rect(pos.x, pos.y, size.x, size.y)
            imgui.end()
        imgui.end_frame()
    return rects


def test_every_tile_toggled_to_floating_opens_inside_the_work_area() -> None:
    tiles, scenes = _open_frames()
    frames = scenes.on_screen_frames()
    _paint(tiles, frames)
    for frame in frames:
        tiles.raised(key := HubScopedKey(frame.hub, frame.frame_id))
        _paint(tiles, frames, passes=1)
        assert tiles.selected == key
        tiles.apply(TileAction.TOGGLE_FLOAT)
        _paint(tiles, frames, passes=1)

    rects = _paint(tiles, frames)

    area = DockBar.area_above(imgui.get_main_viewport())
    bottom = area.y + area.height
    below = {
        name: rect
        for name, rect in rects.items()
        if rect.y < area.y or rect.y + rect.height > bottom
    }
    assert below == {}
