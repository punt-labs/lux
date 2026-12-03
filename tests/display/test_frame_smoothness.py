"""FrameSmoothness -- one frame meter shared by the frame turn and the window."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, Mock

import pytest

from punt_lux.display.frame_meter import FrameMeter
from punt_lux.display.frame_smoothness import FrameSmoothness
from punt_lux.display.frame_timing import FrameTiming
from punt_lux.display.frame_turn import FrameTurn
from tests.display.imgui_doubles import FakeImGui


def _standard_smoothness(
    monkeypatch: pytest.MonkeyPatch, ticks: list[float]
) -> FrameSmoothness:
    """Build through ``standard()`` over a meter on an injected clock."""
    readings = iter(ticks)
    meter = FrameMeter(
        clock=lambda: next(readings),
        idle_interval_ms=lambda: 33.3,
        is_idling=lambda: False,
    )
    monkeypatch.setattr(FrameMeter, "standard", classmethod(lambda _cls: meter))
    return FrameSmoothness.standard()


def _turn_on(smoothness: FrameSmoothness) -> FrameTurn:
    sink: Any = Mock()
    return FrameTurn(
        sockets=sink,
        sender=sink,
        cross_host=None,
        queries=sink,
        timing=FrameTiming.standard(smoothness.meter),
    )


def test_opening_the_window_through_the_owner_shows_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    smoothness = _standard_smoothness(monkeypatch, [1.0])
    imgui = FakeImGui()

    smoothness.open_window()
    smoothness.render_window(imgui)

    assert imgui.titles == ["Performance###performance"]


def test_the_standard_window_shows_the_frames_the_turn_swapped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Three swaps are two intervals; the fourth reading is the summary's own "now".
    smoothness = _standard_smoothness(monkeypatch, [1.0, 1.016, 1.033, 1.050])
    turn = _turn_on(smoothness)
    imgui = FakeImGui()

    turn.after_swap()
    turn.after_swap()
    turn.after_swap()
    smoothness.open_window()
    smoothness.render_window(imgui)

    assert "2 frames in the last" in imgui.texts[0]


def test_a_binding_with_no_readable_bar_signature_fails_at_construction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unreadable = MagicMock()
    unreadable.plot_bars.__doc__ = "no signature here"
    monkeypatch.setattr(
        "punt_lux.display.renderers.imgui.bar_series_plotter.implot", unreadable
    )

    with pytest.raises(RuntimeError, match="cannot read implot"):
        FrameSmoothness.standard()
