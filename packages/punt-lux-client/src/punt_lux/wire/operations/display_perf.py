"""DisplayPerf -- how smoothly the Display painted over its last minute."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Literal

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

    # An older Display never sent ``has_active_time``; say so rather than let the
    # bare "Field required" read as a Display bug.
    OLDER_DISPLAY: ClassVar[str] = (
        "the Display runs an older version than this Hub and does not report "
        "has_active_time; run `lux display restart`"
    )

    kind: Literal["ok"] = "ok"
    window_seconds: NonNegativeFloat
    frames: NonNegativeInt
    p50_ms: NonNegativeFloat
    p95_ms: NonNegativeFloat
    p99_ms: NonNegativeFloat
    max_ms: NonNegativeFloat
    slow_frames: NonNegativeInt
    # Time-weighted shares: a frame counts for its duration, so a 500 ms stall is
    # half a second of stutter. "Active" excludes frames the runner idled on
    # purpose; ``fluid_threshold_ms`` makes the split self-describing.
    fluid_threshold_ms: NonNegativeFloat
    # False when the window holds no active time; the two active shares are then
    # 0.0 by default and say nothing about smoothness.
    has_active_time: bool
    fluid_active_pct: NonNegativeFloat
    below_active_pct: NonNegativeFloat
    idle_window_pct: NonNegativeFloat
    # Frames in each whole second of the window, oldest first; a stall is a hole.
    fps_per_second: list[NonNegativeInt]

    @classmethod
    def from_payload(cls, payload: Mapping[str, object]) -> DisplayPerf | OpError:
        """Build from the display's ``frame_perf`` reply, or reject it."""
        try:
            return cls.model_validate(payload)
        except ValidationError as exc:
            if cls._is_older_display(exc):
                return OpError(code="fault", reason=cls.OLDER_DISPLAY)
            return OpError.from_reply(exc)

    @classmethod
    def older_display_fault(cls, body: bytes) -> OpError | None:
        """Return the older-Display fault for a raw reply body, else ``None``.

        For REST callers that decode the body themselves: only the one missing
        field an older Display lacks is reported; any other problem returns ``None``
        so the caller's generic decode path still handles it.
        """
        try:
            cls.model_validate_json(body)
        except ValidationError as exc:
            if cls._is_older_display(exc):
                return OpError(code="fault", reason=cls.OLDER_DISPLAY)
        return None

    @staticmethod
    def _is_older_display(exc: ValidationError) -> bool:
        """Return whether the one thing wrong is the field an older Display lacks."""
        return [(e["type"], e["loc"]) for e in exc.errors()] == [
            ("missing", ("has_active_time",))
        ]

    def to_text(self) -> str:
        """Render the readout as the lines the CLI prints."""
        return (
            f"frames: {self.frames} in the last {self.window_seconds:.0f} s\n"
            f"interval ms: p50 {self.p50_ms:.1f}  p95 {self.p95_ms:.1f}  "
            f"p99 {self.p99_ms:.1f}  max {self.max_ms:.1f}\n"
            f"slow frames: {self.slow_frames}\n"
            f"{self._active_time_line()}\n"
            f"window time idle: {self.idle_window_pct:.1f}%\n"
            f"frames per second, oldest first: "
            f"{' '.join(str(n) for n in self.fps_per_second) or 'none yet'}"
        )

    def _active_time_line(self) -> str:
        if not self.has_active_time:
            return "active time: no active frames in the window"
        return (
            f"active time: {self.fluid_active_pct:.1f}% fluid "
            f"(<= {self.fluid_threshold_ms:.0f} ms), "
            f"{self.below_active_pct:.1f}% below"
        )
