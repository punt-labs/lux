"""FramePainter -- paints one frame's ImGui window: name, body and buttons."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.frame_controls import FrameControls
from punt_lux.display.frame_presentation import FramePresentation

if TYPE_CHECKING:
    from punt_lux.display.frame_body import FrameBody
    from punt_lux.display.frame_presentation import Gesture
    from punt_lux.display.geometry_capture import GeometryCapture
    from punt_lux.display.interaction_outbox import InteractionOutbox
    from punt_lux.display.menus.frame_info_button import FrameInfoButton
    from punt_lux.display.replica import Frame, SceneReplica
    from punt_lux.display.replica.address_rendering import AddressRendering
    from punt_lux.display.tiled_frames import TiledFrames
    from punt_lux.display.window_placement import WindowPlacement

__all__ = ["FramePainter"]


@final
class FramePainter:
    """Paint a frame's window and report the gesture the user made on it."""

    _addressing: AddressRendering
    _tiles: TiledFrames
    _body: FrameBody
    _info: FrameInfoButton
    _geometry: GeometryCapture
    __slots__ = ("_addressing", "_body", "_geometry", "_info", "_tiles")

    def __new__(
        cls,
        *,
        addressing: AddressRendering,
        tiles: TiledFrames,
        body: FrameBody,
        info: FrameInfoButton,
        geometry: GeometryCapture,
    ) -> Self:
        self = super().__new__(cls)
        self._addressing = addressing
        self._tiles = tiles
        self._body = body
        self._info = info
        self._geometry = geometry
        return self

    def paint_all(
        self,
        imgui: Any,
        placement: WindowPlacement,
        scenes: SceneReplica,
        outbox: InteractionOutbox,
    ) -> None:
        """Apply gestures during the visible pass and paint its overlays last."""
        minimized_frames: list[str] = []
        for frame in placement.frames:
            result, hovered = self.paint(frame, imgui, placement)
            if hovered:
                self._tiles.select_under_pointer(frame, imgui)
            if result == "minimized":
                minimized_frames.append(frame.frame_id)
            elif result == "ended":
                scenes.departure.of_close(frame, outbox.emit)
        placement.raise_floats(
            imgui, placement.frames, self._addressing.frame_window_label
        )
        for fid in minimized_frames:
            scenes.minimize(fid)
        self._tiles.paint_over(imgui, self._addressing, placement)

    def paint(
        self, frame: Frame, imgui: Any, placement: WindowPlacement
    ) -> tuple[Gesture, bool]:
        """Paint ``frame``; return the window gesture made and the hover state."""
        label = self._addressing.frame_window_label(frame)
        # A close button only where the frame's declaration lets the user end it.
        p_open = True if frame.end_button.offered else None
        expanded, still_open = placement.begin(
            frame,
            imgui,
            label,
            p_open=p_open,
            flags=FramePresentation.flags(frame, imgui),
        )
        placement.keep_fitted(frame, imgui)
        self._tiles.painted(frame, imgui, is_open=expanded)
        hovered = imgui.is_window_hovered(
            imgui.HoveredFlags_.root_and_child_windows.value
        )
        gesture = FramePresentation.gesture(open_=still_open)
        if gesture == "none":
            self._paint_body(frame, imgui, placement, expanded=expanded)
            gesture = self._paint_chrome(frame, imgui, placement)
        if gesture == "none":
            # Record the painted rect after contents lay out, so an auto-resized
            # frame captures its final size, not a stale one. Display-local, never
            # Hub state.
            self._geometry.record_frame(frame.frame_id)
        imgui.end()
        return gesture, hovered

    def _paint_body(
        self, frame: Frame, imgui: Any, placement: WindowPlacement, *, expanded: bool
    ) -> None:
        """Mark the end button painted; when expanded, paint the info glyph and body."""
        frame.end_button.painted()
        if not expanded:
            return
        if placement.has_title_bar(frame):
            self._info.render(frame, imgui)
        with (
            placement.content_clip(frame, imgui),
            placement.item_width(frame, imgui),
        ):
            self._body.render(frame, imgui)

    def _paint_chrome(
        self, frame: Frame, imgui: Any, placement: WindowPlacement
    ) -> Gesture:
        """Paint the border name and the frame's buttons; return their gesture."""
        placement.paint_name(frame, imgui, self._addressing.frame_title(frame))
        controls = FrameControls(imgui, placement.theme)
        pressed = controls.paint(frame, is_tile=not placement.has_title_bar(frame))
        if pressed == "info":
            mouse = imgui.get_mouse_pos()
            self._info.open(frame, (mouse.x, mouse.y))
            return "none"
        return pressed
