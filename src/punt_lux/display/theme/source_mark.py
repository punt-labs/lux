"""Attribution beside a frame name, without a layout item or a popup action."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Self

from punt_lux.display.theme.scale import Scale

if TYPE_CHECKING:
    from imgui_bundle import ImVec2

    from punt_lux.display.replica.frame import Frame


@dataclass(frozen=True, slots=True)
class SourceMark:
    """A window-scoped Tab stop named by the Hub's publication record."""

    label: str = ""

    @classmethod
    def of(cls, frame: Frame) -> Self:
        """Read the current replica; every scene carries the same frame origin."""
        scene = next(iter(frame.scenes.values()), None)
        origin = scene.frame_provenance if scene is not None else None
        if origin is None:
            return cls()
        lines = ["Frame source", f"Host: {origin.host}", f"Client: {origin.client}"]
        if origin.project:
            lines.append(f"Project: {origin.project}")
        if origin.passive:
            lines.append("Passive publication")
        return cls("\n".join(lines))

    @property
    def width(self) -> float:
        """Reserve space only for attributed tiles."""
        return Scale.px(16.0) if self.label else 0.0

    def beside(self, imgui: Any, end: float, mid: float) -> None:
        """Center the mark on the tile's top border after the fitted name."""
        if side := self.width:
            low = imgui.ImVec2(end - side, mid - side / 2)
            high = imgui.ImVec2(end, mid + side / 2)
            self.paint(imgui, low, high)

    def paint_snapshot(self, imgui: Any) -> None:
        """Draw only the source disc on the captured window, without an input item."""
        if not self.label:
            return
        origin = imgui.get_window_pos()
        height = imgui.get_frame_height()
        side = min(self.width, height)
        right = origin.x + imgui.get_window_width() - imgui.get_style().frame_padding.x
        middle = origin.y + height / 2
        low = imgui.ImVec2(right - side, middle - side / 2)
        high = imgui.ImVec2(right, middle + side / 2)
        draw = imgui.get_window_draw_list()
        draw.push_clip_rect(low, high, intersect_with_current_clip_rect=False)
        try:
            self._disc(imgui, low, high, reveal=False)
        finally:
            draw.pop_clip_rect()

    def paint(self, imgui: Any, low: ImVec2, high: ImVec2) -> None:
        """Paint the mark and expose the same label on hover and Tab focus."""
        if not self.label:
            return
        imgui.push_clip_rect(low, high, intersect_with_current_clip_rect=False)
        try:
            rect = imgui.internal.ImRect(low, high)
            key = imgui.get_id(self.label + "###lux_frame_source")
            # Tab visits inputable items even with arrow navigation disabled.
            flags = imgui.internal.ItemFlagsPrivate_.inputable.value
            flags |= imgui.ItemFlags_.no_nav_default_focus.value
            if not imgui.internal.item_add(rect, key, None, flags):
                return
            keyboard = self._keyboard(imgui, key)
            reveal = imgui.is_item_hovered() or keyboard
            self._disc(imgui, low, high, reveal=reveal)
        finally:
            imgui.pop_clip_rect()
        if keyboard:
            size = imgui.get_io().display_size
            pivot = (float(high.x > size.x / 2), float(high.y > size.y / 2))
            imgui.set_next_window_pos((high.x, high.y), pivot=pivot)
        if reveal and imgui.begin_tooltip():
            try:
                imgui.text_unformatted(self.label)
            finally:
                imgui.end_tooltip()

    @staticmethod
    def _keyboard(imgui: Any, key: int) -> bool:
        # ImGui can focus the only item on arrival. Reveal only after navigation.
        storage = imgui.get_state_storage()
        if imgui.is_key_pressed(imgui.Key.tab) and imgui.is_window_focused():
            storage.set_bool(key, val=True)
        elif imgui.is_key_pressed(imgui.Key.escape) or not imgui.is_item_focused():
            storage.set_bool(key, val=False)
        return bool(imgui.is_item_focused() and storage.get_bool(key))

    @staticmethod
    def _disc(imgui: Any, low: ImVec2, high: ImVec2, *, reveal: bool) -> None:
        draw = imgui.get_window_draw_list()
        colour = imgui.Col_.text if reveal else imgui.Col_.text_disabled
        ink = imgui.get_color_u32(colour.value)
        x, y = (low.x + high.x) / 2, (low.y + high.y) / 2
        radius = (high.x - low.x) * 0.4
        draw.add_circle((x, y), radius, ink)
        draw.add_circle_filled((x, y - radius * 0.42), radius * 0.15, ink)
        draw.add_line((x, y), (x, y + radius * 0.55), ink, radius * 0.25)


NO_SOURCE = SourceMark()
