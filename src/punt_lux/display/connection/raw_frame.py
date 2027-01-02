"""RawFrame -- the pixels read from the back buffer, not yet an image."""

from __future__ import annotations

import base64
import io
import math
from dataclasses import dataclass, field
from typing import final

from PIL import Image

from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.operations.display_probe import Screenshot

__all__ = ["RawFrame", "RoomFrame"]

# Aim a little under the limit: PNG size does not fall exactly with area.
_MARGIN = 0.95


@final
@dataclass(frozen=True, slots=True)
class RawFrame:
    """RGBA bytes as ``glReadPixels`` returns them: the bottom row comes first.

    Holding the bytes keeps the render thread's part of a screenshot to the GL
    read; flipping, compressing and encoding them is the connection side's work.
    """

    width: int
    height: int
    pixels: bytes = field(repr=False)

    def labelled(self, number: int, name: str) -> RoomFrame:
        """Keep the Room label at paint time through asynchronous PNG encoding."""
        return RoomFrame(self, number, name)

    def screenshot(self, limit: int = Screenshot.LIMIT) -> Screenshot:
        """Encode the frame as a base64 PNG, top row first, at most ``limit`` long.

        A frame too large for the limit is scaled down whole, never cropped.

        Raises:
            ValueError: not even a one-pixel picture fits ``limit``.
        """
        screen = Image.frombytes("RGBA", (self.width, self.height), self.pixels)
        screen = screen.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        image = screen
        while True:
            buffer = io.BytesIO()
            # The default level takes seconds longer on a large photo screen, past
            # what a caller waits, and saves almost no bytes.
            image.save(buffer, format="PNG", compress_level=1)
            length = 4 * ((buffer.tell() + 2) // 3)
            if length <= limit:
                break
            scale = math.sqrt(limit / length) * _MARGIN
            size = (
                max(1, int(image.width * scale)),
                max(1, int(image.height * scale)),
            )
            if size == image.size:
                msg = f"no picture of the screen fits in {limit} bytes"
                raise ValueError(msg)
            image = screen.resize(size, Image.Resampling.LANCZOS, reducing_gap=3.0)
        return Screenshot(
            png=base64.b64encode(buffer.getbuffer()).decode("ascii"),
            width=image.width,
            height=image.height,
            captured_width=self.width,
            captured_height=self.height,
        )


@final
@dataclass(frozen=True, slots=True)
class RoomFrame:
    """A Room image with the label recorded on the render thread."""

    raw: RawFrame
    room_number: int
    room_name: str

    def payload(self) -> dict[str, object]:
        """Encode a scoped picture and its label together for the Hub."""
        try:
            picture = self.raw.screenshot()
        except ProgrammerError:
            raise
        except Exception as exc:  # extension failures may quote raw pixel content
            raise ValueError(type(exc).__name__) from exc
        return {
            **picture.model_dump(exclude={"kind"}),
            "room_number": self.room_number,
            "room_name": self.room_name,
        }
