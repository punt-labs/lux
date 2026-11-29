"""DisplayPerf -- how smoothly the Display painted over its last minute."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    NonNegativeFloat,
    NonNegativeInt,
    ValidationError,
)

from punt_lux.wire.operations.common import OpError

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["DisplayPerf"]


class DisplayPerf(BaseModel):
    """Frame intervals (buffer swap to buffer swap) over the recent window.

    Measured inside the Display process and proxied; never Hub state. A frame is
    slow when its interval passes the Display's slow threshold, which already
    allows for the idle frame rate.
    """

    model_config = ConfigDict(frozen=True)

    kind: Literal["ok"] = "ok"
    window_seconds: NonNegativeFloat
    frames: NonNegativeInt
    p50_ms: NonNegativeFloat
    p95_ms: NonNegativeFloat
    p99_ms: NonNegativeFloat
    max_ms: NonNegativeFloat
    slow_frames: NonNegativeInt

    @classmethod
    def from_payload(cls, payload: Mapping[str, object]) -> DisplayPerf | OpError:
        """Build from the display's ``frame_perf`` reply, or reject it."""
        try:
            return cls.model_validate(payload)
        except ValidationError as exc:
            return OpError.from_reply(exc)

    def to_text(self) -> str:
        """Render the readout as the lines the CLI prints."""
        return (
            f"frames: {self.frames} in the last {self.window_seconds:.0f} s\n"
            f"interval ms: p50 {self.p50_ms:.1f}  p95 {self.p95_ms:.1f}  "
            f"p99 {self.p99_ms:.1f}  max {self.max_ms:.1f}\n"
            f"slow frames: {self.slow_frames}"
        )
