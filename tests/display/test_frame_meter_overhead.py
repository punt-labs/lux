"""The frame meter's per-frame cost, measured with the production clock."""

from __future__ import annotations

import time

import pytest

from punt_lux.display.frame_meter import FrameMeter

_FRAMES = 200_000
# A frame at 60 Hz is 16,667 us. 20 us is 0.12 % of it; the measured cost is far
# below that, so this catches only an accidental per-frame sort or allocation burst.
_BUDGET_US = 20.0


@pytest.mark.slow
def test_swapped_costs_microseconds_per_frame() -> None:
    meter = FrameMeter(idle_interval_ms=lambda: 33.3)
    meter.swapped()

    start = time.perf_counter()
    for _ in range(_FRAMES):
        meter.swapped()
    per_frame_us = (time.perf_counter() - start) / _FRAMES * 1e6

    assert per_frame_us < _BUDGET_US
