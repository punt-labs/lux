"""The wire values of an owner's end notice: what is owed, and its acknowledgement."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict

from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.header_value import HeaderValue

__all__ = ["AckEndFrame", "OwedEnd"]


class OwedEnd(BaseModel):
    """An end the Hub owes an owner: the frame the user closed, and which one.

    ``frame_id`` is the owner's own name for the frame. ``generation`` tells a
    replayed notice for an ended frame from the frame that replaced it under the
    same name.
    """

    model_config = ConfigDict(frozen=True)

    frame_id: str
    generation: FrameGeneration
    HEADER: ClassVar[str] = "X-Lux-Owner-End"

    def to_headers(self) -> dict[str, str]:
        """Encode the exact showing as a removal condition, never a grant."""
        return {self.HEADER: HeaderValue.sent(self.model_dump_json())}

    @classmethod
    def from_header(cls, value: str) -> OwedEnd:
        """Reject malformed conditions rather than treating them as absent."""
        return cls.model_validate_json(HeaderValue.declared(value), strict=True)


class AckEndFrame(BaseModel):
    """The owner's acknowledgement that its end handler ran for this notice."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["end_ack"] = "end_ack"
    frame_id: str
    generation: FrameGeneration
