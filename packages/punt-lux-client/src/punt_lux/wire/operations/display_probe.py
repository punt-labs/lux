"""Screenshot and ping results — display facts a probe reads back."""

from __future__ import annotations

import base64
from typing import Annotated, ClassVar, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

__all__ = ["Pong", "Screenshot"]

# A PNG header holds each side in four bytes.
type _Side = Annotated[int, Field(gt=0, lt=2**32)]


class Screenshot(BaseModel):
    """A picture of the display, carried to the caller as base64 PNG text.

    ``width`` and ``height`` are the picture's own; the ``captured_`` pair is the
    screen's, which is larger when the picture was shrunk to fit the limit.
    Neither the repr nor a validation error ever holds the picture.
    """

    model_config = ConfigDict(frozen=True, hide_input_in_errors=True)

    # What model providers accept for one picture, counted in base64 bytes.
    LIMIT: ClassVar[int] = 5 * 1024 * 1024

    kind: Literal["ok"] = "ok"
    png: str = Field(repr=False)
    width: _Side
    height: _Side
    captured_width: _Side
    captured_height: _Side

    @model_validator(mode="after")
    def _check(self) -> Self:
        if len(self.png) > self.LIMIT:
            msg = f"picture is over the {self.LIMIT} byte limit: {len(self.png)}"
            raise ValueError(msg)
        head = base64.b64decode(self.png, validate=True)[:24]
        size = self.width.to_bytes(4) + self.height.to_bytes(4)
        if head[:8] != b"\x89PNG\r\n\x1a\n" or head[16:] != size:
            msg = f"picture is not a {self.width} x {self.height} PNG"
            raise ValueError(msg)
        if self.width > self.captured_width or self.height > self.captured_height:
            msg = "picture is larger than the screen it was captured from"
            raise ValueError(msg)
        return self

    @property
    def data(self) -> bytes:
        """The PNG's bytes."""
        return base64.b64decode(self.png)

    @property
    def caption(self) -> str:
        """One line naming the picture's size, and the screen's if it was shrunk."""
        size = f"Lux, {self.width} x {self.height}"
        screen = (self.captured_width, self.captured_height)
        if (self.width, self.height) == screen:
            return size
        return f"{size}, shrunk from {screen[0]} x {screen[1]} to fit"


class Pong(BaseModel):
    """Report the result of a completed ping round-trip."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["ok"] = "ok"
    rtt_seconds: float
