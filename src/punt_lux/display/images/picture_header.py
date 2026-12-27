"""PictureHeader -- the size of the picture an element shows, when it can be shown."""

from __future__ import annotations

import base64
import hashlib
import io
from collections import OrderedDict
from pathlib import Path
from typing import ClassVar, Self, final

from PIL import Image

from punt_lux.display.images.capped_image import CappedImage
from punt_lux.display.images.extent import Extent
from punt_lux.wire.model.elements.image import ImageElement

__all__ = ["PictureHeader"]


@final
class PictureHeader:
    """Read the size of the picture an element shows."""

    KEPT: ClassVar[int] = 256
    # Sizes already decoded, so a picture sent again does not stall the painting.
    _KNOWN: ClassVar[OrderedDict[str, Extent]] = OrderedDict()

    _element: ImageElement
    __slots__ = ("_element",)

    def __new__(cls, element: ImageElement) -> Self:
        self = super().__new__(cls)
        self._element = element
        return self

    def size(self) -> Extent:
        """Return the picture's size, unknown when it cannot be shown.

        The pixels are decoded once per source, so a file cut short is unknown
        too.  ``TextureCache`` reports a failed picture when it is painted, so
        nothing is logged here.
        """
        try:
            key = self._key()
        except (OSError, ValueError):
            return Extent.unknown()
        if (known := self._KNOWN.get(key)) is None:
            known = self._KNOWN[key] = self._decoded()
            if len(self._KNOWN) > self.KEPT:
                self._KNOWN.popitem(last=False)
        return known

    def _key(self) -> str:
        """Name the source: a file by its state on disk, data by its hash."""
        if (path := self._element.path) is not None:
            stat = Path(path).stat()
            return f"{path}:{stat.st_mtime_ns}:{stat.st_size}"
        return hashlib.sha256((self._element.data or "").encode()).hexdigest()

    def _decoded(self) -> Extent:
        try:
            with CappedImage.open(self._source()) as picture:
                picture.load()
                width, height = picture.size
        except (ValueError, OSError, SyntaxError, Image.DecompressionBombError):
            return Extent.unknown()
        return Extent(float(width), float(height))

    def _source(self) -> Path | io.BytesIO:
        if (path := self._element.path) is not None:
            return Path(path)
        return io.BytesIO(base64.b64decode(self._element.data or "", validate=True))
