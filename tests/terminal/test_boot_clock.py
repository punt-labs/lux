"""The clock terminal ages and Display run times are told by."""

from __future__ import annotations

import time

from punt_lux.terminal.boot_clock import BootClock


def test_it_runs_forward_from_boot_and_counts_at_least_the_time_awake() -> None:
    before = BootClock.seconds()

    after = BootClock.seconds()

    assert 0 < before <= after
    assert after >= time.monotonic() - 1.0
