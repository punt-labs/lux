"""ElementTextures -- the texture cache as one element loads from it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from punt_lux.display.gl_texture import Texture
    from punt_lux.display.texture_cache import TextureCache

__all__ = ["ElementTextures"]


@final
@dataclass(frozen=True, slots=True)
class ElementTextures:
    """Name the element on each load, so a failure can be reported against it.

    An element's source loads itself through a loader that takes only the
    source, so the element's name travels in the loader.
    """

    cache: TextureCache
    element_id: str

    def get_or_load(self, path: str) -> Texture | None:
        """Return the texture for ``path``."""
        return self.cache.get_or_load(path, self.element_id)

    def get_or_load_data(self, data: str) -> Texture | None:
        """Return the texture for a base64 image blob."""
        return self.cache.get_or_load_data(data, self.element_id)
