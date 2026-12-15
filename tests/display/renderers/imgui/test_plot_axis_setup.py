"""PlotAxisSetup and the plot renderer forward padding, ticks and lock to ImPlot."""

from __future__ import annotations

from typing import Literal, cast
from unittest.mock import MagicMock

import pytest
from imgui_bundle import imgui, implot

from punt_lux.display.renderers.imgui.plot import ImGuiPlotRenderer
from punt_lux.display.renderers.imgui.plot_axis_setup import PlotAxisSetup
from punt_lux.wire.model.elements import PlotElement
from punt_lux.wire.model.elements.plot_axis import PlotAxis
from punt_lux.wire.model.elements.plot_series import PlotSeries

_AXIS = PlotAxis()
_SETUP_MOD = "punt_lux.display.renderers.imgui.plot_axis_setup"
_PLOT_MOD = "punt_lux.display.renderers.imgui.plot"


def _fake_implot() -> MagicMock:
    """A fake implot that keeps the real enums and records every call."""
    fake = MagicMock()
    fake.ImAxis_ = implot.ImAxis_
    fake.AxisFlags_ = implot.AxisFlags_
    fake.Flags_ = implot.Flags_
    fake.LegendFlags_ = implot.LegendFlags_
    fake.Location_ = implot.Location_
    fake.begin_plot.return_value = True
    return fake


def _bars(
    *,
    x_axis: PlotAxis = _AXIS,
    y_axis: PlotAxis = _AXIS,
    interaction: Literal["interactive", "static"] = "interactive",
    x_label: str = "",
    y_label: str = "",
) -> PlotElement:
    return PlotElement(
        id="p",
        x_label=x_label,
        y_label=y_label,
        x_axis=x_axis,
        y_axis=y_axis,
        interaction=interaction,
        series=(PlotSeries("n", "bar", (0.0, 1.0, 2.0), (2.0, 5.0, 3.0)),),
    )


def _two_lines(
    *, interaction: Literal["interactive", "static"] = "interactive"
) -> PlotElement:
    return PlotElement(
        id="p",
        interaction=interaction,
        series=(
            PlotSeries("a", "line", (0.0, 1.0), (1.0, 2.0)),
            PlotSeries("b", "line", (0.0, 1.0), (2.0, 3.0)),
        ),
    )


def _calls(fake: MagicMock, name: str) -> list[tuple[object, ...]]:
    return [c.args for c in getattr(fake, name).call_args_list]


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    fake = _fake_implot()
    monkeypatch.setattr(f"{_SETUP_MOD}.implot", fake)
    monkeypatch.setattr(f"{_PLOT_MOD}.implot", fake)
    monkeypatch.setattr(f"{_PLOT_MOD}.imgui", MagicMock())
    return fake


class TestAxisSetup:
    def test_category_labels_become_ticks_on_the_slot_indices(
        self, fake: MagicMock
    ) -> None:
        elem = _bars(x_axis=PlotAxis(categories=("a", "b", "c")))
        PlotAxisSetup(elem).apply()
        x_ticks = _calls(fake, "setup_axis_ticks")[0]
        assert x_ticks[1:] == ([0.0, 1.0, 2.0], ["a", "b", "c"])

    def test_integer_ticks_set_a_whole_number_format_and_explicit_ticks(
        self, fake: MagicMock
    ) -> None:
        elem = _bars(y_axis=PlotAxis(integer_ticks=True), interaction="static")
        PlotAxisSetup(elem).apply()
        assert _calls(fake, "setup_axis_format") == [(implot.ImAxis_.y1, "%.0f")]
        _, values, _ = _calls(fake, "setup_axis_ticks")[0]
        assert all(v == int(v) for v in cast("list[float]", values))

    def test_limits_are_padded_beyond_the_data(self, fake: MagicMock) -> None:
        PlotAxisSetup(_bars()).apply()
        y_axis, lo, hi, _ = _calls(fake, "setup_axis_limits")[1]
        assert y_axis == implot.ImAxis_.y1
        assert lo == 0.0  # bars rest on the baseline; padding is only at the top
        assert hi == pytest.approx(5.25)

    def test_negative_bars_end_at_zero_with_padding_below(
        self, fake: MagicMock
    ) -> None:
        elem = PlotElement(
            id="p", series=(PlotSeries("n", "bar", (0.0, 1.0), (-2.0, -5.0)),)
        )
        PlotAxisSetup(elem).apply()
        _, lo, hi, _ = _calls(fake, "setup_axis_limits")[1]
        assert (lo, hi) == (pytest.approx(-5.25), 0.0)

    def test_line_series_keep_padding_on_both_sides(self, fake: MagicMock) -> None:
        elem = PlotElement(
            id="p", series=(PlotSeries("n", "line", (0.0, 1.0), (0.0, 10.0)),)
        )
        PlotAxisSetup(elem).apply()
        _, lo, hi, _ = _calls(fake, "setup_axis_limits")[1]
        assert (lo, hi) == (pytest.approx(-0.5), pytest.approx(10.5))

    def test_the_demo_chart_gets_round_ticks_from_zero(self, fake: MagicMock) -> None:
        elem = PlotElement(
            id="p",
            interaction="static",
            y_axis=PlotAxis(integer_ticks=True),
            series=(PlotSeries("t", "bar", (0.0, 1.0, 2.0), (412.0, 58.0, 9.0)),),
        )
        PlotAxisSetup(elem).apply()
        _, values, _ = _calls(fake, "setup_axis_ticks")[0]
        assert values == [0.0, 100.0, 200.0, 300.0, 400.0]

    def test_an_interactive_integer_axis_sets_the_format_but_no_explicit_ticks(
        self, fake: MagicMock
    ) -> None:
        PlotAxisSetup(_bars(y_axis=PlotAxis(integer_ticks=True))).apply()
        assert _calls(fake, "setup_axis_format") == [(implot.ImAxis_.y1, "%.0f")]
        assert _calls(fake, "setup_axis_ticks") == []

    def test_default_axes_leave_ticks_to_implot(self, fake: MagicMock) -> None:
        PlotAxisSetup(_bars()).apply()
        assert _calls(fake, "setup_axis_ticks") == []

    def test_an_interactive_plot_sets_limits_once(self, fake: MagicMock) -> None:
        PlotAxisSetup(_bars()).apply()
        assert _calls(fake, "setup_axis_limits")[0][3] == imgui.Cond_.once

    def test_a_static_plot_pins_limits_every_frame_and_locks_the_axis(
        self, fake: MagicMock
    ) -> None:
        PlotAxisSetup(_bars(interaction="static")).apply()
        assert _calls(fake, "setup_axis_limits")[0][3] == imgui.Cond_.always
        assert _calls(fake, "setup_axis")[0][2] == implot.AxisFlags_.lock

    def test_axis_labels_are_forwarded(self, fake: MagicMock) -> None:
        PlotAxisSetup(_bars(x_label="kind", y_label="count")).apply()
        assert [c[1] for c in _calls(fake, "setup_axis")] == ["kind", "count"]


class TestPlotFlags:
    @staticmethod
    def _paint(elem: PlotElement) -> None:
        factory = MagicMock()
        factory.bar_plotter.plot = MagicMock()
        ImGuiPlotRenderer(elem, factory)._paint_plot(elem)

    def test_a_static_plot_ignores_inputs_menus_and_box_select(
        self, fake: MagicMock
    ) -> None:
        self._paint(_bars(interaction="static"))
        flags = _calls(fake, "begin_plot")[0][2]
        expected = (
            implot.Flags_.no_inputs
            | implot.Flags_.no_menus
            | implot.Flags_.no_box_select
        )
        assert flags == expected

    def test_a_single_named_series_keeps_its_legend(self, fake: MagicMock) -> None:
        self._paint(_bars())
        assert _calls(fake, "begin_plot")[0][2] == implot.Flags_.none

    def test_a_single_unnamed_series_hides_its_legend(self, fake: MagicMock) -> None:
        elem = PlotElement(
            id="p", series=(PlotSeries("", "line", (0.0, 1.0), (1.0, 2.0)),)
        )
        self._paint(elem)
        assert _calls(fake, "begin_plot")[0][2] == implot.Flags_.no_legend

    def test_several_unnamed_series_hide_the_legend(self, fake: MagicMock) -> None:
        elem = PlotElement(
            id="p",
            series=(
                PlotSeries("", "line", (0.0, 1.0), (1.0, 2.0)),
                PlotSeries("", "line", (0.0, 1.0), (2.0, 3.0)),
            ),
        )
        self._paint(elem)
        assert _calls(fake, "begin_plot")[0][2] == implot.Flags_.no_legend

    def test_a_static_plot_legend_has_no_toggle_buttons(self, fake: MagicMock) -> None:
        self._paint(_two_lines(interaction="static"))
        assert _calls(fake, "setup_legend")[0][1] == implot.LegendFlags_.no_buttons

    def test_an_interactive_plot_legend_keeps_its_toggle_buttons(
        self, fake: MagicMock
    ) -> None:
        self._paint(_two_lines())
        assert _calls(fake, "setup_legend") == []

    def test_a_multi_series_interactive_plot_keeps_every_default(
        self, fake: MagicMock
    ) -> None:
        elem = PlotElement(
            id="p",
            series=(
                PlotSeries("a", "line", (0.0, 1.0), (1.0, 2.0)),
                PlotSeries("b", "line", (0.0, 1.0), (2.0, 3.0)),
            ),
        )
        self._paint(elem)
        assert _calls(fake, "begin_plot")[0][2] == implot.Flags_.none
