"""ScreenshotCaptured -- a frame the render thread read, to be encoded."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.display.connection.raw_frame import RoomFrame
    from punt_lux.wire.model import QueryRequest

__all__ = ["ScreenshotCaptured"]


@final
@dataclass(frozen=True, slots=True)
class ScreenshotCaptured:
    """The frame read for ``generation``'s ``request``, to be encoded and sent."""

    generation: ClientGeneration
    request: QueryRequest
    frame: RoomFrame
