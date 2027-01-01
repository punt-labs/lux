"""Project one Room into an isolated ImGui frame without visiting it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from imgui_bundle import imgui

from punt_lux.display.framebuffer_capture import FramebufferCapture, ScreenReadError
from punt_lux.display.menus.hidden_id import MenuHiddenId
from punt_lux.display.replica.address_rendering import AddressRendering
from punt_lux.display.room_scene import RoomScene
from punt_lux.display.texture_cache import TextureCache
from punt_lux.display.theme.source_mark import SourceMark
from punt_lux.display.tiling.place_key import PlaceKey
from punt_lux.display.tiling.placement import Mode

if TYPE_CHECKING:
    from punt_lux.display.connection.raw_frame import RoomFrame
    from punt_lux.display.float_geometry import FloatGeometry
    from punt_lux.display.float_stack import FloatStack
    from punt_lux.display.replica import Frame, SceneReplica
    from punt_lux.display.settings.split_positions import SplitPositions
    from punt_lux.display.terminal.remote_pools import RemotePools
    from punt_lux.display.tiling.room import Room
    from punt_lux.display.tiling.tile_layout import TileLayout
    from punt_lux.wire.model.geometry import Rect

__all__ = ["RoomCapture"]


@final
@dataclass(frozen=True, slots=True)
class RoomCapture:
    """Read the live layout only on demand, after the frame has settled."""

    _layout: TileLayout
    _floats: FloatGeometry
    _stack: FloatStack
    _scenes: SceneReplica
    _terminals: RemotePools
    _splits: SplitPositions

    def current_room_id(self) -> str:
        """Read the visible Room's permanent ID at the instant of a user action."""
        return self._layout.rooms.current.id

    def read(self, ident: str) -> RoomFrame:
        """Capture a permanent Room ID, including when that Room is on screen."""
        try:
            room = self._layout.rooms.by_id(ident)
        except KeyError:
            raise ScreenReadError("Room capture unavailable") from None
        textures = TextureCache()
        try:
            frame = FramebufferCapture.offscreen(lambda: self._paint(room, textures))
            return frame.labelled(room.number, room.name)
        finally:
            textures.cleanup()

    def _paint(self, room: Room, textures: TextureCache) -> None:
        windows = self._windows(room)
        titles = AddressRendering()
        for frame, _ in windows:
            titles.note_connection(frame.hub, frame.hub.wire_token)
        for index, (frame, rect) in enumerate(windows):
            if rect.width and rect.height:
                imgui.set_next_window_pos(imgui.ImVec2(rect.x, rect.y))
                imgui.set_next_window_size(imgui.ImVec2(rect.width, rect.height))
            else:
                offset = float(30 * (index + 1))
                imgui.set_next_window_pos(imgui.ImVec2(offset, offset))
                imgui.set_next_window_size(imgui.ImVec2(*self._size(frame)))
            imgui.begin(
                titles.frame_window_label(frame),
                flags=imgui.WindowFlags_.no_inputs,
            )
            try:
                SourceMark.of(frame).paint_snapshot(imgui)
                self._body(frame, textures)
            finally:
                imgui.end()

    def _windows(self, room: Room) -> list[tuple[Frame, Rect]]:
        tiles: list[tuple[Frame, Rect]] = []
        floating: list[tuple[Frame, Rect]] = []
        saved = self._floats.rects
        for frame in self._scenes.on_screen_frames():
            key = frame.key
            place = self._layout.placement_in(key, room)
            if place.mode is Mode.HIDDEN:
                continue
            if place.mode in (Mode.FREE, Mode.FLOATING):
                floating.append((frame, saved.get(PlaceKey.of(key), place.rect)))
            else:
                tiles.append((frame, place.rect))
        # Only the visible pass may change kept levels. New floats with no
        # saved level come to the front in their arrival order.
        levels = {place: i for i, place in enumerate(self._stack.order)}
        floating.sort(
            key=lambda pair: levels.get(PlaceKey.of(pair[0].key), len(levels))
        )
        return tiles + floating

    @staticmethod
    def _size(frame: Frame) -> tuple[int, int]:
        return frame.scenes[frame.scene_order[0]].frame_size or (480, 320)

    def _body(self, frame: Frame, textures: TextureCache) -> None:
        names = frame.scene_order
        stacked = frame.hints.layout == "stack" and len(names) > 1
        if not stacked:
            names = [frame.active_tab or names[0]]
        splits = self._splits.for_capture()
        for name in names:
            source = frame.scenes[name]
            if stacked:
                label = MenuHiddenId.compose_renamable(source.title or name, name)
                if not imgui.collapsing_header(
                    label, flags=imgui.TreeNodeFlags_.default_open
                ):
                    continue
            imgui.push_id(name)
            try:
                if self._scenes.departure.lost.holds(frame.hub, name):
                    imgui.text_unformatted("Disconnected")
                else:
                    scene = RoomScene(frame.hub, self._terminals, textures, splits)
                    scene.paint(source, self._scenes)
            finally:
                imgui.pop_id()
