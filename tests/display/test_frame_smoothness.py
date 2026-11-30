"""FrameSmoothness -- one frame meter shared by the frame turn and the window."""

from __future__ import annotations

from punt_lux.display.frame_smoothness import FrameSmoothness


def test_the_window_opens_through_the_owner() -> None:
    smoothness = FrameSmoothness.standard()

    smoothness.open_window()

    assert smoothness._window.is_open  # test seam: the window is private


def test_the_window_reads_the_meter_the_turn_feeds() -> None:
    smoothness = FrameSmoothness.standard()

    smoothness.meter.swapped()

    assert smoothness.meter.summary().frames == 0  # first swap only starts the clock
