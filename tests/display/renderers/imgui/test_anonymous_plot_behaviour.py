"""An id-less interactive plot keeps the viewer's view for one arrival, no longer."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest
from imgui_bundle import imgui, implot

from punt_lux.display.renderers.imgui.plot import ImGuiPlotRenderer
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.elements import PlotElement
from punt_lux.wire.model.elements.plot_axis import PlotAxis
from punt_lux.wire.model.elements.plot_series import PlotSeries

if TYPE_CHECKING:
    from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory

_MODULES = ("plot_axis_setup", "plot_viewport", "plot")


def _ticks(fake: MagicMock) -> list[float]:
    """Return the tick values the last frame placed on the y axis."""
    return list(fake.setup_axis_ticks.call_args_list[-1].args[1])


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    fake = MagicMock()
    fake.ImAxis_ = implot.ImAxis_
    fake.AxisFlags_ = implot.AxisFlags_
    fake.Flags_ = implot.Flags_
    fake.LegendFlags_ = implot.LegendFlags_
    fake.Location_ = implot.Location_
    fake.begin_plot.return_value = True
    # The viewer has zoomed the y axis to 0..10 while the producer sent 0..1000.
    fake.get_plot_limits.return_value = SimpleNamespace(
        x=SimpleNamespace(min=0.0, max=1.0), y=SimpleNamespace(min=0.0, max=10.0)
    )
    for module in _MODULES:
        monkeypatch.setattr(f"punt_lux.display.renderers.imgui.{module}.implot", fake)
    monkeypatch.setattr("punt_lux.display.renderers.imgui.plot.imgui", MagicMock())
    return fake


def _plot() -> PlotElement:
    return PlotElement(
        id="",
        y_axis=PlotAxis(integer_ticks=True, padding=0.0),
        series=(PlotSeries("n", "line", (0.0, 1.0), (0.0, 1000.0)),),
    )


def _arrive(factory: ImGuiRendererFactory, plot: PlotElement) -> None:
    factory.receive(SceneMessage(id="s1", elements=[plot], frame_id="s1"), MagicMock())


def _frame(factory: ImGuiRendererFactory, plot: PlotElement) -> None:
    ImGuiPlotRenderer(plot, factory)._paint_widget()


def test_a_second_frame_ticks_the_range_the_viewer_zoomed_to(
    real_imgui_factory: ImGuiRendererFactory, fake: MagicMock
) -> None:
    plot = _plot()
    _arrive(real_imgui_factory, plot)
    _frame(real_imgui_factory, plot)
    _frame(real_imgui_factory, plot)
    assert _ticks(fake) == [0.0, 2.0, 4.0, 6.0, 8.0, 10.0]


class _ImPlotModel:
    """Apply limits the way ImPlot does: once per push id, or always when forced.

    ImPlot keeps a plot's view under the push id; ``Cond_.once`` sets the limits
    only the first time it sees that id, which is why a reused id keeps the
    earlier plot's view and ignores the new push's limits.
    """

    def __init__(self, fake: MagicMock, imgui_mock: MagicMock) -> None:
        self._imgui = imgui_mock
        self._seen: set[object] = set()
        self.applied: list[object] = []
        fake.setup_axis_limits.side_effect = self._limits

    def _limits(self, axis: int, _lo: float, _hi: float, cond: object) -> None:
        if axis != implot.ImAxis_.y1:
            return
        key = self._imgui.push_id.call_args_list[-1].args[0]
        if cond == imgui.Cond_.always or key not in self._seen:
            self.applied.append(key)
        self._seen.add(key)


@pytest.fixture
def model(fake: MagicMock, monkeypatch: pytest.MonkeyPatch) -> _ImPlotModel:
    imgui_mock = MagicMock()
    monkeypatch.setattr("punt_lux.display.renderers.imgui.plot.imgui", imgui_mock)
    return _ImPlotModel(fake, imgui_mock)


def test_the_viewers_zoom_is_left_alone_after_the_first_frame(
    real_imgui_factory: ImGuiRendererFactory, model: _ImPlotModel
) -> None:
    plot = _plot()
    _arrive(real_imgui_factory, plot)
    _frame(real_imgui_factory, plot)
    _frame(real_imgui_factory, plot)
    assert len(model.applied) == 1


def test_a_reused_id_still_applies_the_new_pushs_limits(
    real_imgui_factory: ImGuiRendererFactory, model: _ImPlotModel
) -> None:
    # The same object arriving again stands for a later push whose plot landed at
    # an address an earlier plot held; ImPlot must see a plot it has not seen.
    plot = _plot()
    for _ in range(2):
        _arrive(real_imgui_factory, plot)
        _frame(real_imgui_factory, plot)
        _frame(real_imgui_factory, plot)
    assert len(model.applied) == 2


def test_a_reused_id_gets_a_push_id_no_earlier_plot_had(
    real_imgui_factory: ImGuiRendererFactory,
    fake: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    imgui_mock = MagicMock()
    monkeypatch.setattr("punt_lux.display.renderers.imgui.plot.imgui", imgui_mock)
    plot = _plot()
    keys = []
    for _ in range(2):
        _arrive(real_imgui_factory, plot)
        _frame(real_imgui_factory, plot)
        keys.append(imgui_mock.push_id.call_args_list[0].args[0])
        imgui_mock.reset_mock()
    assert keys[0] != keys[1]
