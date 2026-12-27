"""Measure how smoothly the Display paints: the time between buffer swaps."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, ClassVar, Self, final

import imgui_bundle

from punt_lux.display.frame_window import FrameSummary, FrameWindow

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["FrameMeter"]


@final
class FrameMeter:
    """Record each frame's swap-to-swap interval and answer the live readout.

    Called once per frame from the swap callback, so the interval is what the
    user sees: the whole frame, including the vsync wait and ImGui's own work,
    not only the code Lux runs inside it.
    """

    # 3 missed frames at 60 Hz. A frame this long is a visible hitch, and it sits
    # above the 33 ms interval of the 30 fps idle rate, so idling is not slowness.
    SLOW_MS: ClassVar[float] = 50.0
    # The user can lower the idle rate; frames paced by it must not read as slow.
    _IDLE_MARGIN: ClassVar[float] = 1.5

    _clock: Callable[[], float]
    _idle_interval_ms: Callable[[], float]
    _is_idling: Callable[[], bool]
    _window: FrameWindow
    _last_swap: float
    __slots__ = ("_clock", "_idle_interval_ms", "_is_idling", "_last_swap", "_window")

    def __new__(
        cls,
        *,
        clock: Callable[[], float] = time.perf_counter,
        idle_interval_ms: Callable[[], float],
        is_idling: Callable[[], bool],
    ) -> Self:
        self = super().__new__(cls)
        self._clock = clock
        self._idle_interval_ms = idle_interval_ms
        self._is_idling = is_idling
        self._window = FrameWindow()
        # Negative: no swap has happened, so the first one has no interval.
        self._last_swap = -1.0
        return self

    @classmethod
    def standard(cls) -> Self:
        """Build a meter whose idle pacing is the live window's idle rate."""
        return cls(
            idle_interval_ms=cls._live_idle_interval_ms,
            is_idling=cls._live_is_idling,
        )

    def swapped(self) -> None:
        """Note that a buffer swap just completed."""
        now = self._clock()
        last = self._last_swap
        self._last_swap = now
        if last < 0:
            return
        interval_ms = (now - last) * 1000.0
        self._window.record(
            now,
            interval_ms,
            slow=self._is_slow(interval_ms),
            idle=self._is_idling(),
        )

    def summary(self) -> FrameSummary:
        """Return the summary of the last minute of frames.

        Sorts every live sample, so call it on a timer (the Performance window
        reads it at most once a second), never once per frame.
        """
        return self._window.summary(self._clock())

    def _is_slow(self, interval_ms: float) -> bool:
        # The idle rate is read only for a frame already past SLOW_MS: a call into
        # ImGui on every frame buys nothing when almost all frames are fast.
        if interval_ms <= self.SLOW_MS:
            return False
        return interval_ms > self._IDLE_MARGIN * self._idle_interval_ms()

    @staticmethod
    def _live_idle_interval_ms() -> float:
        return 1000.0 / imgui_bundle.hello_imgui.get_runner_params().fps_idling.fps_idle

    @staticmethod
    def _live_is_idling() -> bool:
        # The runner's own flag, not an inference from the interval: a slow active
        # frame and an idle-paced one can be the same length.
        return imgui_bundle.hello_imgui.get_runner_params().fps_idling.is_idling
