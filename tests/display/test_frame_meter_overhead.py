"""What the swap callback costs per frame, measured with the production clocks."""

from __future__ import annotations

import time

import imgui_bundle
import pytest

from punt_lux.display.frame_meter import FrameMeter
from punt_lux.display.stall_log import StallLog

_FRAMES = 200_000
# A frame at 60 Hz is 16,667 us. 20 us is 0.12 % of it; the measured cost is far
# below that, so this catches only an accidental per-frame sort or allocation burst.
_BUDGET_US = 20.0


@pytest.mark.slow
def test_swapped_costs_microseconds_per_frame() -> None:
    # get_runner_params() needs a running app; reading the same attribute off a
    # RunnerParams costs the same pybind call the production reader makes.
    params = imgui_bundle.hello_imgui.RunnerParams()
    meter = FrameMeter(
        idle_interval_ms=lambda: 33.3, is_idling=lambda: params.fps_idling.is_idling
    )
    meter.swapped()

    start = time.perf_counter()
    for _ in range(_FRAMES):
        meter.swapped()
    per_frame_us = (time.perf_counter() - start) / _FRAMES * 1e6

    assert per_frame_us < _BUDGET_US


@pytest.mark.slow
def test_watching_for_a_stall_costs_microseconds_per_frame() -> None:
    stalls = StallLog.standard()
    stalls.swapped()

    start = time.perf_counter()
    for _ in range(_FRAMES):
        stalls.swapped()
    per_frame_us = (time.perf_counter() - start) / _FRAMES * 1e6

    assert per_frame_us < _BUDGET_US
