# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false, reportMissingModuleSource=false
"""Raw OpenGL texture upload/delete — the GL calls TextureCache delegates to."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from punt_lux.display.images.picture_error import PictureError

if TYPE_CHECKING:
    from PIL.Image import Image as PILImage


@dataclass(frozen=True, slots=True)
class Texture:
    """An uploaded picture: its GL texture id and its size in pixels."""

    id: int
    width: int
    height: int


class GLTexture:
    """OpenGL texture primitives: upload a decoded image, delete by id.

    Kept apart from ``TextureCache`` so the caching/eviction policy has no
    direct OpenGL dependency of its own — every GL call in the display's
    texture path funnels through this one class.
    """

    @staticmethod
    def upload(img: PILImage) -> Texture:
        """Upload an RGBA PIL image as an OpenGL texture with its mipmaps.

        A picture past the card's largest texture is shrunk in place to fit; the
        returned size stays the picture's own.

        Raises:
            PictureError: the card refused it; no texture id is left behind.
        """
        import OpenGL.GL as GL
        from OpenGL.error import Error as GLFailure

        width, height = img.size
        limit = int(GL.glGetIntegerv(GL.GL_MAX_TEXTURE_SIZE))
        if max(width, height) > limit:
            img.thumbnail((limit, limit))

        tex_id = int(GL.glGenTextures(1))
        is_uploaded = False
        try:
            data = np.array(img, dtype=np.uint8)
            GL.glBindTexture(GL.GL_TEXTURE_2D, tex_id)
            # Mipmaps keep thin lines visible when shrunk, for a third more memory.
            GL.glTexParameteri(
                GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR_MIPMAP_LINEAR
            )
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
            GL.glTexImage2D(
                GL.GL_TEXTURE_2D,
                0,
                GL.GL_RGBA,
                data.shape[1],
                data.shape[0],
                0,
                GL.GL_RGBA,
                GL.GL_UNSIGNED_BYTE,
                data,
            )
            GL.glGenerateMipmap(GL.GL_TEXTURE_2D)
            is_uploaded = True
        except (GLFailure, MemoryError) as exc:
            msg = f"The graphics card refused the picture: {type(exc).__name__}"
            raise PictureError(msg) from exc
        finally:
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
            if not is_uploaded:
                GL.glDeleteTextures(1, [tex_id])
        return Texture(tex_id, width, height)

    @staticmethod
    def delete(tex_id: int | None) -> None:
        """Delete one OpenGL texture by id; a no-op for a failure record's ``None``."""
        if tex_id is None:
            return
        import OpenGL.GL as GL

        GL.glDeleteTextures(1, [tex_id])
