"""The last minute of frame intervals, for the live smoothness readout."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import ClassVar, Self, final

__all__ = ["FrameSummary", "FrameWindow"]


@final
@dataclass(frozen=True, slots=True)
class FrameSummary:
    """What the readout reports about one window of frames."""

    window_seconds: float
    frames: int
    p50_ms: float
    p95_ms: float
    p99_ms: float
    max_ms: float
    slow_frames: int

    def to_payload(self) -> dict[str, float | int]:
        """Return the summary as the display's query reply."""
        return {
            "window_seconds": self.window_seconds,
            "frames": self.frames,
            "p50_ms": self.p50_ms,
            "p95_ms": self.p95_ms,
            "p99_ms": self.p99_ms,
            "max_ms": self.max_ms,
            "slow_frames": self.slow_frames,
        }


@final
class FrameWindow:
    """Frame intervals from the last ``WINDOW_SECONDS``, bounded in count too.

    Recording is one append plus a pop of anything that has aged out, so the
    per-frame cost is constant; sorting for percentiles happens only when the
    readout is asked for, never on the render path.
    """

    WINDOW_SECONDS: ClassVar[float] = 60.0
    # 60 s at a 240 Hz display is 14,400 swaps; the cap holds that with margin and
    # bounds memory if a clock jump keeps old samples from ever aging out.
    MAX_SAMPLES: ClassVar[int] = 16384

    _samples: deque[tuple[float, float, bool]]
    __slots__ = ("_samples",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._samples = deque(maxlen=cls.MAX_SAMPLES)
        return self

    def record(self, at: float, interval_ms: float, *, slow: bool) -> None:
        """Add one frame that ended at ``at`` seconds, dropping what has aged out."""
        samples = self._samples
        samples.append((at, interval_ms, slow))
        horizon = at - self.WINDOW_SECONDS
        while samples[0][0] < horizon:
            samples.popleft()

    def percentile(self, p: float, now: float) -> float:
        """Return the nearest-rank ``p``-th percentile interval, 0.0 when empty."""
        if not 0 <= p <= 100:
            msg = f"percentile must be within 0..100, got {p}"
            raise ValueError(msg)
        return self._nearest_rank(self._intervals(now), p)

    def summary(self, now: float) -> FrameSummary:
        """Summarize the frames inside the window ending at ``now``."""
        horizon = now - self.WINDOW_SECONDS
        live = [s for s in self._samples if s[0] >= horizon]
        intervals = sorted(s[1] for s in live)
        return FrameSummary(
            window_seconds=self.WINDOW_SECONDS,
            frames=len(live),
            p50_ms=self._nearest_rank(intervals, 50),
            p95_ms=self._nearest_rank(intervals, 95),
            p99_ms=self._nearest_rank(intervals, 99),
            max_ms=intervals[-1] if intervals else 0.0,
            slow_frames=sum(1 for s in live if s[2]),
        )

    def _intervals(self, now: float) -> list[float]:
        horizon = now - self.WINDOW_SECONDS
        return sorted(s[1] for s in self._samples if s[0] >= horizon)

    @staticmethod
    def _nearest_rank(sorted_ms: list[float], p: float) -> float:
        if not sorted_ms:
            return 0.0
        rank = max(1, math.ceil(p / 100 * len(sorted_ms)))
        return sorted_ms[rank - 1]
