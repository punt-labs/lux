"""PictureLoader -- turn a picture's path or inline data into a texture."""

from __future__ import annotations

import base64
import io
from pathlib import Path
from typing import final

from PIL import Image

from punt_lux.display.gl_texture import GLTexture, Texture
from punt_lux.display.images.capped_image import CappedImage
from punt_lux.display.images.picture_error import PictureError
from punt_lux.kernel.programmer_error import ProgrammerError

__all__ = ["PictureLoader"]


@final
class PictureLoader:
    """Decode a source and upload it; it keeps nothing."""

    __slots__ = ()

    def from_path(self, path: str) -> Texture:
        """Load an image file.

        Raises:
            PictureError: the file is missing, unreadable or refused.
        """
        if not Path(path).is_file():
            msg = f"Image file not found: {path}"
            raise PictureError(msg)
        try:
            img = self._rgba(path)
        except ProgrammerError:
            raise
        except Exception as exc:  # a file is untrusted: any decoder may fail on it
            msg = f"Failed to load image: {path}: {exc}"
            raise PictureError(msg) from exc
        return GLTexture.upload(img)

    def from_data(self, data: str) -> Texture:
        """Load a base64 image blob.

        Raises:
            PictureError: the data is empty, malformed, past the pixel cap or
                refused.
        """
        if not data:
            msg = (
                "The Hub sent no picture: the file is unreadable, not a picture, "
                "or over the size limit"
            )
            raise PictureError(msg)
        try:
            img = self._rgba(io.BytesIO(base64.b64decode(data, validate=True)))
        except (ValueError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
            msg = (
                f"Failed to decode inline image data ({len(data)} base64 chars): {exc}"
            )
            raise PictureError(msg) from exc
        return GLTexture.upload(img)

    @staticmethod
    def _rgba(source: str | io.BytesIO) -> Image.Image:
        return CappedImage.open(source).convert("RGBA")
