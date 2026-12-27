"""Place native input targets on top of a canvas without changing its layout."""

from __future__ import annotations

from typing import TYPE_CHECKING, final

from imgui_bundle import imgui

from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.interaction import ValueChanged

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.draw import DrawElement
    from punt_lux.wire.model.elements.draw_region import DrawRegion


@final
class DrawTargets:
    """Use ImGui's own clipping, active item and release rules for canvas clicks."""

    @classmethod
    def paint(cls, canvas: DrawElement, origin: imgui.ImVec2) -> None:
        """Return the cursor to the start before the canvas reserves its space."""
        imgui.push_id(canvas.id.encode("utf-8").hex())
        try:
            for region in canvas.regions:
                value = canvas.selection_value(region.id)
                if cls._clicked(region, origin, value):
                    canvas.fire(
                        ValueChanged(
                            scene_id=SceneId("__display__"),
                            element_id=ElementId(canvas.id),
                            owner_id=ClientId("__display__"),
                            value=value,
                        )
                    )
        finally:
            imgui.pop_id()
            imgui.set_cursor_screen_pos(origin)

    @staticmethod
    def _clicked(region: DrawRegion, origin: imgui.ImVec2, value: str) -> bool:
        pos, size = region.origin, region.size
        imgui.set_cursor_screen_pos(imgui.ImVec2(origin.x + pos.x, origin.y + pos.y))
        key = value.encode("utf-8").hex()
        clicked = imgui.invisible_button(key, imgui.ImVec2(size.x, size.y))
        if imgui.is_item_hovered():
            imgui.set_mouse_cursor(imgui.MouseCursor_.hand)
        return clicked
