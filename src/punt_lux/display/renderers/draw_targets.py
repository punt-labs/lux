"""Place native input targets on top of a canvas without changing its layout."""

from __future__ import annotations

from typing import TYPE_CHECKING, final

from imgui_bundle import imgui

from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.interaction import ValueChanged

if TYPE_CHECKING:
    from punt_lux.display.renderers.canvas_view import CanvasView
    from punt_lux.wire.model.elements.draw import DrawElement
    from punt_lux.wire.model.elements.draw_region import DrawRegion


@final
class DrawTargets:
    """Use ImGui's own clipping, active item and release rules for canvas clicks."""

    @classmethod
    def paint(cls, canvas: DrawElement, view: CanvasView) -> None:
        """Return the cursor to the start before the canvas reserves its space."""
        imgui.push_id(canvas.id.encode("utf-8").hex())
        try:
            for region in canvas.open_regions:
                if cls._clicked(region, view):
                    canvas.fire(
                        ValueChanged(
                            scene_id=SceneId("__display__"),
                            element_id=ElementId(canvas.id),
                            owner_id=ClientId("__display__"),
                            value=canvas.selection_value(region.id),
                        )
                    )
        finally:
            imgui.pop_id()
            imgui.set_cursor_screen_pos(view.origin)

    @staticmethod
    def _clicked(region: DrawRegion, view: CanvasView) -> bool:
        imgui.set_cursor_screen_pos(view.point(region.origin))
        # A held button must keep its id when the scene is shown again, so the
        # id holds what the user sees and nothing that counts installations.
        key = repr(region.to_dict()).encode("utf-8").hex()
        clicked = imgui.invisible_button(key, view.size(region.size.x, region.size.y))
        if imgui.is_item_hovered():
            imgui.set_mouse_cursor(imgui.MouseCursor_.hand)
        return clicked
