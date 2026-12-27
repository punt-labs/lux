# pyright: reportMissingModuleSource=false
"""ImGuiImageRenderer — Renderer-Protocol adapter for ``ImageElement``.

Paints through a per-paint ``ImageRenderer`` (which uploads path-sourced images
through the factory's shared ``TextureCache`` and falls back to alt text).
``LeafRenderer`` adds the shared tooltip pass and records the leaf's rect; its
``measuring`` group spans the image plus any alt fallback the leaf paints, so the
recorded rect covers the whole leaf.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, final

from imgui_bundle import imgui

from punt_lux.display.images.extent import Extent
from punt_lux.display.images.picture_view import PictureView
from punt_lux.display.images.picture_viewer import PictureViewer
from punt_lux.display.renderers.image_renderer import ImageRenderer
from punt_lux.display.renderers.imgui.leaf import LeafRenderer
from punt_lux.wire.model.elements.image import ImageElement

if TYPE_CHECKING:
    from punt_lux.display.gl_texture import Texture

__all__ = ["ImGuiImageRenderer"]


@final
class ImGuiImageRenderer(LeafRenderer[ImageElement]):
    """Paint an ImageElement via ImageRenderer + the shared tooltip pass."""

    __slots__ = ()

    def _paint_widget(self) -> None:
        """Draw the picture, its viewer, or its alt-text fallback."""
        ImageRenderer(self._factory.texture_cache).render(self._elem, self._view)

    def _view(self, texture: Texture, source: str) -> None:
        """Paint the zoomable viewer over this element's kept view."""
        state = self._factory.widget_state
        key = f"{self._elem.id}{state.PICTURE_VIEW_SUFFIX}"
        if not isinstance(view := state.get(key), PictureView):
            state.set(key, view := PictureView())
        trailing = self._factory.arrival.trailing(self._elem)
        below = 0.0
        if trailing:
            below = trailing.height(
                self._factory.geometry.recorder.snapshot(),
                self._factory.popups.scene.local,
                spacing=imgui.get_style().item_spacing.y,
                rule=imgui.get_style().separator_size,
            )
        imgui.push_id(self._elem.id)
        PictureViewer(view).paint(
            texture.id,
            source,
            Extent(float(texture.width), float(texture.height)),
            room="own"
            if state.get(f"frame{state.STACKED_SUFFIX}")
            else self._factory.arrival.room_for(self._elem),
            below=below,
        )
        imgui.pop_id()
