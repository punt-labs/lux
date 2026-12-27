"""CappedImage -- open a picture upright, refusing one too large to decode."""

from __future__ import annotations

import io
import struct
from pathlib import Path
from typing import ClassVar, final

from PIL import Image, ImageOps

__all__ = ["CappedImage"]


@final
class CappedImage:
    """The one pixel cap every reader of a picture shares.

    The cap is 8K UHD, 128 MiB as RGBA. PIL only refuses past twice its own
    warning limit, so a small hostile file could otherwise take hundreds of
    megabytes to decode (DES-111).
    """

    MAX_PIXELS: ClassVar[int] = 7680 * 4320

    @classmethod
    def open(cls, source: str | Path | io.BytesIO) -> Image.Image:
        """Open ``source``, check its size, then turn it as its EXIF tag says.

        Raises:
            ValueError: the picture is past the pixel cap.
            OSError: the source is not a readable picture.
        """
        picture = Image.open(source)
        width, height = picture.size
        if width * height > cls.MAX_PIXELS:
            picture.close()
            msg = (
                f"image is {width}x{height} pixels, past the Display's cap of "
                f"{cls.MAX_PIXELS} pixels"
            )
            raise ValueError(msg)
        with picture:
            return cls._upright(picture)

    @staticmethod
    def _upright(picture: Image.Image) -> Image.Image:
        """Return ``picture`` turned, or as stored when its tags are damaged."""
        try:
            return ImageOps.exif_transpose(picture)
        # PIL packs the tags again after turning, and damaged ones do not pack.
        except (TypeError, struct.error):
            return picture.copy()
