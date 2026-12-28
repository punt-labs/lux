"""ScreenshotCaptured -- a frame the render thread read, to be encoded."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.display.connection.raw_frame import RawFrame

__all__ = ["ScreenshotCaptured"]


@final
@dataclass(frozen=True, slots=True)
class ScreenshotCaptured:
    """The frame read for ``generation``, to be encoded and sent back."""

    generation: ClientGeneration
    frame: RawFrame
