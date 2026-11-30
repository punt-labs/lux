"""FpsChart -- opens, limits and closes its ImPlot frame correctly."""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import numpy as np
import pytest

from punt_lux.display import perf_chart
from punt_lux.display.perf_chart import FpsChart
from punt_lux.display.perf_series import FpsSeries
from punt_lux.display.renderers.imgui.bar_series_plotter import BarSeriesPlotter


def _series(fps: tuple[int, ...] = (100, 90, 80)) -> FpsSeries:
    return FpsSeries.of(fps)


class _ImPlot:
    """Records what the chart asks ImPlot to do."""

    ImAxis_ = SimpleNamespace(x1="x1", y1="y1")
    Cond_ = SimpleNamespace(always="always")

    def __init__(self, *, begins: bool = True) -> None:
        self.events: list[tuple[Any, ...]] = []
        self._begins = begins

    def begin_plot(self, *args: Any) -> bool:
        self.events.append(("begin", args[0]))
        return self._begins

    def end_plot(self) -> None:
        self.events.append(("end",))

    def setup_axes(self, x: str, y: str) -> None:
        self.events.append(("axes", x, y))

    def setup_axis_limits(self, axis: str, lo: float, hi: float, _cond: str) -> None:
        self.events.append(("limits", axis, lo, hi))


class _Plotter:
    def __init__(self, *, takes_x: bool = True, raises: bool = False) -> None:
        self.takes_explicit_x = takes_x
        self.plotted: list[tuple[str, list[float], list[float]]] = []
        self._raises = raises

    def plot(self, label: str, x: Any, y: Any) -> None:
        self.plotted.append((label, x.tolist(), y.tolist()))
        if self._raises:
            msg = "plot failed"
            raise RuntimeError(msg)


def _install(
    monkeypatch: pytest.MonkeyPatch, implot: _ImPlot, plotter: _Plotter
) -> None:
    monkeypatch.setattr(perf_chart, "implot", implot)
    shared = SimpleNamespace(shared=lambda: plotter)
    monkeypatch.setattr(perf_chart, "BarSeriesPlotter", shared)


def test_an_empty_series_opens_no_plot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    implot = _ImPlot()
    _install(monkeypatch, implot, _Plotter())

    FpsChart().paint(_series(()))

    assert implot.events == []


def test_a_plot_that_does_not_begin_is_not_ended(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    implot = _ImPlot(begins=False)
    plotter = _Plotter()
    _install(monkeypatch, implot, plotter)

    FpsChart().paint(_series())

    assert implot.events == [("begin", "##fps_history")]
    assert plotter.plotted == []


def test_the_plot_is_ended_when_drawing_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    implot = _ImPlot()
    _install(monkeypatch, implot, _Plotter(raises=True))

    with pytest.raises(RuntimeError, match="plot failed"):
        FpsChart().paint(_series())

    assert implot.events[-1] == ("end",)


def test_the_limits_span_the_seconds_and_the_peak(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    implot = _ImPlot()
    plotter = _Plotter()
    series = _series()
    _install(monkeypatch, implot, plotter)

    FpsChart().paint(series)

    limits = [e for e in implot.events if e[0] == "limits"]
    assert limits == [
        ("limits", "x1", -4.0, 0.0),
        ("limits", "y1", 0.0, series.y_max),
    ]
    assert plotter.plotted == [("fps", [-3.0, -2.0, -1.0], [100.0, 90.0, 80.0])]


def test_a_binding_without_x_gets_limits_that_hold_bars_at_their_index(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    implot = _ImPlot()
    _install(monkeypatch, implot, _Plotter(takes_x=False))

    FpsChart().paint(_series())

    limits = [e for e in implot.events if e[0] == "limits"]
    assert limits[0] == ("limits", "x1", -0.5, 2.5)


def test_a_binding_without_x_is_handed_indices(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plotter = _Plotter(takes_x=False)
    _install(monkeypatch, _ImPlot(), plotter)

    FpsChart().paint(_series())

    assert plotter.plotted == [("fps", [0.0, 1.0, 2.0], [100.0, 90.0, 80.0])]


def test_the_chart_leaves_the_shared_plotters_one_warning_for_the_users_plot(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    bar_module = "punt_lux.display.renderers.imgui.bar_series_plotter"
    fake_bars = MagicMock()
    fake_bars.plot_bars.__doc__ = (
        "plot_bars(label_id: str, values: ndarray[writable=False], "
        "bar_size: float = 0.67, shift: float = 0, spec: Spec | None = None) -> None"
    )
    monkeypatch.setattr(f"{bar_module}.implot", fake_bars)
    monkeypatch.setattr(perf_chart, "implot", _ImPlot())
    monkeypatch.setattr(BarSeriesPlotter, "_shared", None)

    with caplog.at_level(logging.WARNING):
        FpsChart().paint(_series())
        BarSeriesPlotter.shared().plot(
            "user bars", np.array([10.0, 20.0]), np.array([1.0, 2.0])
        )

    warnings = [r.getMessage() for r in caplog.records if "no x argument" in r.message]
    assert len(warnings) == 1
    assert "user bars" in warnings[0]
