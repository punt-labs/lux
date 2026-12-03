"""The last minute of frame intervals, for the live smoothness readout."""

from __future__ import annotations

import math
from collections import Counter, deque
from dataclasses import dataclass
from typing import ClassVar, Self, final

from punt_lux.display.frame_shares import TimeShares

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
    fluid_threshold_ms: float
    has_active_time: bool
    fluid_active_pct: float
    below_active_pct: float
    idle_window_pct: float
    fps_per_second: tuple[int, ...]

    def to_payload(self) -> dict[str, object]:
        """Return the summary as the display's query reply."""
        return {
            "window_seconds": self.window_seconds,
            "frames": self.frames,
            "p50_ms": self.p50_ms,
            "p95_ms": self.p95_ms,
            "p99_ms": self.p99_ms,
            "max_ms": self.max_ms,
            "slow_frames": self.slow_frames,
            "fluid_threshold_ms": self.fluid_threshold_ms,
            "has_active_time": self.has_active_time,
            "fluid_active_pct": self.fluid_active_pct,
            "below_active_pct": self.below_active_pct,
            "idle_window_pct": self.idle_window_pct,
            "fps_per_second": list(self.fps_per_second),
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
    # A 60 Hz display with room for ordinary vsync jitter: 20 ms is 50 fps. A frame
    # at or under it is fluid; over it, the user can see the motion step.
    FLUID_MS: ClassVar[float] = 20.0

    _samples: deque[tuple[float, float, bool, bool]]
    __slots__ = ("_samples",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._samples = deque(maxlen=cls.MAX_SAMPLES)
        return self

    def record(self, at: float, interval_ms: float, *, slow: bool, idle: bool) -> None:
        """Add one frame that ended at ``at`` seconds, dropping what has aged out.

        ``idle`` marks a frame the runner paced down on purpose; its time is the
        idle share and never counts against smoothness.
        """
        samples = self._samples
        samples.append((at, interval_ms, slow, idle))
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
        live = self._live(now)
        intervals = sorted(s[1] for s in live)
        shares = self._shares(live)
        return FrameSummary(
            window_seconds=self.WINDOW_SECONDS,
            frames=len(live),
            p50_ms=self._nearest_rank(intervals, 50),
            p95_ms=self._nearest_rank(intervals, 95),
            p99_ms=self._nearest_rank(intervals, 99),
            max_ms=max(intervals, default=0.0),
            slow_frames=sum(s[2] for s in live),
            fluid_threshold_ms=self.FLUID_MS,
            has_active_time=shares.has_active_time,
            fluid_active_pct=shares.fluid_active_pct,
            below_active_pct=shares.below_active_pct,
            idle_window_pct=shares.idle_window_pct,
            fps_per_second=self._per_second(live, now),
        )

    def _live(self, now: float) -> list[tuple[float, float, bool, bool]]:
        horizon = now - self.WINDOW_SECONDS
        return [s for s in self._samples if s[0] >= horizon]

    def _shares(self, live: list[tuple[float, float, bool, bool]]) -> TimeShares:
        active = (s[1] for s in live if not s[3])
        idle = (s[1] for s in live if s[3])
        return TimeShares.of(active, idle, self.FLUID_MS)

    def _per_second(
        self, live: list[tuple[float, float, bool, bool]], now: float
    ) -> tuple[int, ...]:
        """Count frames in each whole second the window has fully seen, oldest first.

        A second with no frames reads 0, so a stall shows as a hole. The series
        starts at the first frame the window holds: earlier seconds were not
        observed, which is not the same as having no frames.
        """
        if not live:
            return ()
        last = math.floor(now) - 1
        first = max(math.floor(now) - int(self.WINDOW_SECONDS), math.floor(live[0][0]))
        counts = Counter(math.floor(s[0]) for s in live)
        return tuple(counts.get(second, 0) for second in range(first, last + 1))

    def _intervals(self, now: float) -> list[float]:
        return sorted(s[1] for s in self._live(now))

    @staticmethod
    def _nearest_rank(sorted_ms: list[float], p: float) -> float:
        if not sorted_ms:
            return 0.0
        rank = max(1, math.ceil(p / 100 * len(sorted_ms)))
        return sorted_ms[rank - 1]
