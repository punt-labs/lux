"""RawFrame -- the pixels read from the back buffer, not yet an image."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from PIL import Image

if TYPE_CHECKING:
    from typing import BinaryIO

__all__ = ["RawFrame"]


@final
@dataclass(frozen=True, slots=True)
class RawFrame:
    """RGBA bytes as ``glReadPixels`` returns them: the bottom row comes first.

    Holding the bytes keeps the render thread's part of a screenshot to the GL
    read; flipping and compressing them is the connection side's work.
    """

    width: int
    height: int
    pixels: bytes

    def write_png(self, file: BinaryIO) -> None:
        """Encode the frame as a PNG, top row first, into ``file``."""
        image = Image.frombytes("RGBA", (self.width, self.height), self.pixels)
        image.transpose(Image.Transpose.FLIP_TOP_BOTTOM).save(file, format="PNG")
