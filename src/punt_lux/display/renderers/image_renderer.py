# pyright: reportUnknownMemberType=false, reportMissingModuleSource=false
"""Renderer for ImageElement — uploads via TextureCache, falls back to alt text."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self

from imgui_bundle import ImVec2, imgui

from punt_lux.display.images.element_textures import ElementTextures
from punt_lux.display.images.own_filter import OwnFilter
from punt_lux.display.texture_cache import TextureCache
from punt_lux.wire.model.elements.image import ImageElement

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.gl_texture import Texture

__all__ = ["ImageRenderer"]


class ImageRenderer:
    """Render an ImageElement, uploading path- or data-sourced pixels to a texture."""

    _WRAP_EMS: ClassVar[float] = 24.0

    _texture_cache: TextureCache

    def __new__(cls, texture_cache: TextureCache) -> Self:
        self = super().__new__(cls)
        self._texture_cache = texture_cache
        return self

    def render(self, elem: ImageElement, view: Callable[[Texture, str], None]) -> None:
        """Paint the image, or its alt text when no texture is available.

        Args:
            elem: The image to paint.
            view: Paints a picture that declares no size, given its source.
        """
        texture = self._resolve_texture(elem)
        if texture is None:
            self._say(elem)
        elif elem.width is None and elem.height is None:
            view(texture, elem.path or elem.data or "")
        else:
            with OwnFilter(imgui.get_window_draw_list()):
                shown = self._declared(elem, texture)
                imgui.image(imgui.ImTextureRef(texture.id), shown)

    def _resolve_texture(self, elem: ImageElement) -> Texture | None:
        """Return the element's texture, or ``None`` to fall back to alt text.

        The source dispatches to the right cache leg (path vs data). A source
        that will not load is not a crash: the cache returns ``None`` — having
        logged the failure once — and render() degrades to alt text.
        """
        return elem.source.load_texture(ElementTextures(self._texture_cache, elem.id))

    @classmethod
    def _say(cls, elem: ImageElement) -> None:
        """Write the alt text, wrapped, in place of a picture that cannot show."""
        if elem.alt:
            words = f"[{elem.alt}]"
        elif elem.path:
            words = f"This picture could not be shown: {elem.path}"
        else:
            words = "This picture could not be shown."
        wrap = imgui.get_cursor_pos_x() + cls._WRAP_EMS * imgui.get_font_size()
        imgui.push_text_wrap_pos(wrap)
        imgui.text_wrapped(words)
        imgui.pop_text_wrap_pos()

    @staticmethod
    def _declared(elem: ImageElement, texture: Texture) -> ImVec2:
        """Return the declared size; a missing side keeps the picture's shape."""
        if elem.width is None:
            height = float(elem.height or 0)
            return ImVec2(height * texture.width / texture.height, height)
        width = float(elem.width)
        if elem.height is None:
            return ImVec2(width, width * texture.height / texture.width)
        return ImVec2(width, float(elem.height))
