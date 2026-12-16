"""PlotAxisSetup and the plot renderer forward padding, ticks and lock to ImPlot."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Literal, cast
from unittest.mock import MagicMock

import pytest
from imgui_bundle import imgui, implot

from punt_lux.display.renderers.imgui.anonymous_plots import AnonymousPlots
from punt_lux.display.renderers.imgui.plot import ImGuiPlotRenderer
from punt_lux.display.renderers.imgui.plot_axis_setup import PlotAxisSetup
from punt_lux.display.renderers.imgui.plot_viewport import PlotViewport
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.elements import PlotElement
from punt_lux.wire.model.elements.plot_axis import PlotAxis
from punt_lux.wire.model.elements.plot_series import PlotSeries

_AXIS = PlotAxis()
_SETUP_MOD = "punt_lux.display.renderers.imgui.plot_axis_setup"
_PLOT_MOD = "punt_lux.display.renderers.imgui.plot"
_VIEWPORT_MOD = "punt_lux.display.renderers.imgui.plot_viewport"


def _fake_implot() -> MagicMock:
    """A fake implot that keeps the real enums and records every call."""
    fake = MagicMock()
    fake.ImAxis_ = implot.ImAxis_
    fake.AxisFlags_ = implot.AxisFlags_
    fake.Flags_ = implot.Flags_
    fake.LegendFlags_ = implot.LegendFlags_
    fake.Location_ = implot.Location_
    fake.begin_plot.return_value = True
    fake.get_plot_limits.return_value = SimpleNamespace(
        x=SimpleNamespace(min=0.0, max=1.0), y=SimpleNamespace(min=0.0, max=1.0)
    )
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


def _viewport() -> PlotViewport:
    return PlotViewport(WidgetState(), "p")


def _apply(elem: PlotElement, viewport: PlotViewport | None = None) -> None:
    PlotAxisSetup(elem, viewport or _viewport()).apply()


def _calls(fake: MagicMock, name: str) -> list[tuple[object, ...]]:
    return [c.args for c in getattr(fake, name).call_args_list]


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    fake = _fake_implot()
    monkeypatch.setattr(f"{_SETUP_MOD}.implot", fake)
    monkeypatch.setattr(f"{_PLOT_MOD}.implot", fake)
    monkeypatch.setattr(f"{_VIEWPORT_MOD}.implot", fake)
    monkeypatch.setattr(f"{_PLOT_MOD}.imgui", MagicMock())
    return fake


class TestAxisSetup:
    def test_category_labels_become_ticks_on_the_slot_indices(
        self, fake: MagicMock
    ) -> None:
        elem = _bars(x_axis=PlotAxis(categories=("a", "b", "c")))
        _apply(elem)
        x_ticks = _calls(fake, "setup_axis_ticks")[0]
        assert x_ticks[1:] == ([0.0, 1.0, 2.0], ["a", "b", "c"])

    def test_integer_ticks_set_a_whole_number_format_and_explicit_ticks(
        self, fake: MagicMock
    ) -> None:
        elem = _bars(y_axis=PlotAxis(integer_ticks=True), interaction="static")
        _apply(elem)
        assert _calls(fake, "setup_axis_format") == [(implot.ImAxis_.y1, "%.0f")]
        _, values, _ = _calls(fake, "setup_axis_ticks")[0]
        assert all(v == int(v) for v in cast("list[float]", values))

    def test_limits_are_padded_beyond_the_data(self, fake: MagicMock) -> None:
        _apply(_bars())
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
        _apply(elem)
        _, lo, hi, _ = _calls(fake, "setup_axis_limits")[1]
        assert (lo, hi) == (pytest.approx(-5.25), 0.0)

    def test_line_series_keep_padding_on_both_sides(self, fake: MagicMock) -> None:
        elem = PlotElement(
            id="p", series=(PlotSeries("n", "line", (0.0, 1.0), (0.0, 10.0)),)
        )
        _apply(elem)
        _, lo, hi, _ = _calls(fake, "setup_axis_limits")[1]
        assert (lo, hi) == (pytest.approx(-0.5), pytest.approx(10.5))

    def test_the_demo_chart_gets_round_ticks_from_zero(self, fake: MagicMock) -> None:
        elem = PlotElement(
            id="p",
            interaction="static",
            y_axis=PlotAxis(integer_ticks=True),
            series=(PlotSeries("t", "bar", (0.0, 1.0, 2.0), (412.0, 58.0, 9.0)),),
        )
        _apply(elem)
        _, values, _ = _calls(fake, "setup_axis_ticks")[0]
        assert values == [0.0, 100.0, 200.0, 300.0, 400.0]

    def test_an_unpainted_interactive_integer_axis_ticks_its_configured_range(
        self, fake: MagicMock
    ) -> None:
        _apply(_bars(y_axis=PlotAxis(integer_ticks=True)))
        assert _calls(fake, "setup_axis_format") == [(implot.ImAxis_.y1, "%.0f")]
        _, values, _ = _calls(fake, "setup_axis_ticks")[0]
        assert values == [0.0, 1.0, 2.0, 3.0, 4.0, 5.0]

    def test_a_zoomed_interactive_integer_axis_ticks_the_visible_range(
        self, fake: MagicMock
    ) -> None:
        viewport = _viewport()
        viewport.remember(x=(0.0, 2.0), y=(1.2, 3.8))
        _apply(_bars(y_axis=PlotAxis(integer_ticks=True)), viewport)
        _, values, _ = _calls(fake, "setup_axis_ticks")[0]
        assert values == [2.0, 3.0]

    def test_a_zoom_between_two_whole_numbers_shows_no_ticks(
        self, fake: MagicMock
    ) -> None:
        viewport = _viewport()
        viewport.remember(x=(0.0, 2.0), y=(1.2, 1.8))
        _apply(_bars(y_axis=PlotAxis(integer_ticks=True)), viewport)
        _, values, _ = _calls(fake, "setup_axis_ticks")[0]
        assert values == []

    def test_a_static_integer_axis_ignores_the_remembered_range(
        self, fake: MagicMock
    ) -> None:
        viewport = _viewport()
        viewport.remember(x=(0.0, 2.0), y=(1.2, 1.8))
        elem = _bars(y_axis=PlotAxis(integer_ticks=True), interaction="static")
        _apply(elem, viewport)
        _, values, _ = _calls(fake, "setup_axis_ticks")[0]
        assert values == [0.0, 1.0, 2.0, 3.0, 4.0, 5.0]

    def test_default_axes_leave_ticks_to_implot(self, fake: MagicMock) -> None:
        _apply(_bars())
        assert _calls(fake, "setup_axis_ticks") == []

    def test_an_interactive_plot_sets_limits_once(self, fake: MagicMock) -> None:
        _apply(_bars())
        assert _calls(fake, "setup_axis_limits")[0][3] == imgui.Cond_.once

    def test_a_static_plot_pins_limits_every_frame_and_locks_the_axis(
        self, fake: MagicMock
    ) -> None:
        _apply(_bars(interaction="static"))
        assert _calls(fake, "setup_axis_limits")[0][3] == imgui.Cond_.always
        assert _calls(fake, "setup_axis")[0][2] == implot.AxisFlags_.lock

    def test_new_producer_limits_reach_a_view_the_viewer_has_not_moved(
        self, fake: MagicMock
    ) -> None:
        viewport = _viewport()
        _apply(_bars(), viewport)
        viewport.remember(x=(0.0, 2.0), y=(0.0, 5.25))
        fake.reset_mock()
        taller = PlotElement(
            id="p", series=(PlotSeries("n", "bar", (0.0, 1.0), (2.0, 50.0)),)
        )
        _apply(taller, viewport)
        assert _calls(fake, "setup_axis_limits")[1][3] == imgui.Cond_.always

    def test_new_producer_limits_leave_a_view_the_viewer_has_zoomed(
        self, fake: MagicMock
    ) -> None:
        viewport = _viewport()
        _apply(_bars(), viewport)
        viewport.remember(x=(0.0, 2.0), y=(1.0, 2.0))
        fake.reset_mock()
        taller = PlotElement(
            id="p", series=(PlotSeries("n", "bar", (0.0, 1.0), (2.0, 50.0)),)
        )
        _apply(taller, viewport)
        assert _calls(fake, "setup_axis_limits")[1][3] == imgui.Cond_.once

    def test_an_interactive_category_axis_is_locked_so_fit_cannot_hide_a_slot(
        self, fake: MagicMock
    ) -> None:
        _apply(_bars(x_axis=PlotAxis(categories=("a", "b", "c", "d"))))
        x_axis, y_axis = _calls(fake, "setup_axis")
        assert x_axis[2] == implot.AxisFlags_.lock
        assert y_axis[2] == implot.AxisFlags_.none

    def test_an_interactive_category_axis_pins_its_limits_every_frame(
        self, fake: MagicMock
    ) -> None:
        _apply(_bars(x_axis=PlotAxis(categories=("a", "b", "c", "d"))))
        x_limits, y_limits = _calls(fake, "setup_axis_limits")
        assert x_limits[3] == imgui.Cond_.always
        assert y_limits[3] == imgui.Cond_.once

    def test_axis_labels_are_forwarded(self, fake: MagicMock) -> None:
        _apply(_bars(x_label="kind", y_label="count"))
        assert [c[1] for c in _calls(fake, "setup_axis")] == ["kind", "count"]


def _anonymous_ticks() -> PlotElement:
    """An id-less interactive plot with whole-number y ticks over 0..1000."""
    return PlotElement(
        id="",
        y_axis=PlotAxis(integer_ticks=True, padding=0.0),
        series=(PlotSeries("n", "line", (0.0, 1.0), (0.0, 1000.0)),),
    )


class TestViewportRecording:
    @staticmethod
    def _paint_anonymous(
        elem: PlotElement,
        state: WidgetState,
        fake: MagicMock,
        anonymous: AnonymousPlots | None = None,
    ) -> None:
        fake.get_plot_limits.return_value = SimpleNamespace(
            x=SimpleNamespace(min=0.0, max=1.0), y=SimpleNamespace(min=0.0, max=10.0)
        )
        factory = MagicMock()
        factory.widget_state = state
        factory.plots.anonymous = anonymous or AnonymousPlots()
        ImGuiPlotRenderer(elem, factory)._paint_widget()

    @staticmethod
    def _paint(elem: PlotElement, state: WidgetState, fake: MagicMock) -> None:
        live = SimpleNamespace(
            x=SimpleNamespace(min=0.0, max=3.0), y=SimpleNamespace(min=1.0, max=2.0)
        )
        fake.get_plot_limits.return_value = live
        factory = MagicMock()
        factory.widget_state = state
        ImGuiPlotRenderer(elem, factory)._paint_widget()

    def test_an_interactive_plot_remembers_the_range_it_painted(
        self, fake: MagicMock
    ) -> None:
        state = WidgetState()
        self._paint(_bars(), state, fake)
        assert PlotViewport(state, "p").y_range((0.0, 9.0)) == (1.0, 2.0)

    def test_an_anonymous_plot_writes_no_slot_into_the_scene_state(
        self, fake: MagicMock
    ) -> None:
        state = WidgetState()
        self._paint_anonymous(_anonymous_ticks(), state, fake)
        assert state.observable_snapshot() == {}

    def test_an_anonymous_plot_ticks_the_range_the_viewer_zoomed_to(
        self, fake: MagicMock
    ) -> None:
        anon, elem = AnonymousPlots(), _anonymous_ticks()
        anon.arrive(SceneMessage(id="s1", elements=[elem], frame_id="s1"))
        self._paint_anonymous(elem, WidgetState(), fake, anon)  # 0..10 painted
        fake.reset_mock()
        self._paint_anonymous(elem, WidgetState(), fake, anon)
        ticks = _calls(fake, "setup_axis_ticks")[-1]
        assert ticks[1] == [0.0, 2.0, 4.0, 6.0, 8.0, 10.0]

    def test_a_new_arrival_forgets_the_zoom(self, fake: MagicMock) -> None:
        anon, elem = AnonymousPlots(), _anonymous_ticks()
        msg = SceneMessage(id="s1", elements=[elem], frame_id="s1")
        anon.arrive(msg)
        self._paint_anonymous(elem, WidgetState(), fake, anon)
        anon.arrive(msg)
        fake.reset_mock()
        self._paint_anonymous(elem, WidgetState(), fake, anon)
        assert _calls(fake, "setup_axis_ticks")[-1][1] == [
            0.0,
            200.0,
            400.0,
            600.0,
            800.0,
            1000.0,
        ]

    def test_an_anonymous_plot_scopes_its_push_id_by_arrival(
        self, fake: MagicMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        imgui_mock = MagicMock()
        monkeypatch.setattr(f"{_PLOT_MOD}.imgui", imgui_mock)
        anon, elem = AnonymousPlots(), _anonymous_ticks()
        msg = SceneMessage(id="s1", elements=[elem], frame_id="s1")
        scopes = []
        for _ in range(2):
            anon.arrive(msg)
            self._paint_anonymous(elem, WidgetState(), fake, anon)
            scopes.append(imgui_mock.push_id.call_args_list[0].args[0])
            imgui_mock.reset_mock()
        assert scopes[0] != scopes[1]

    def test_a_static_plot_remembers_nothing(self, fake: MagicMock) -> None:
        state = WidgetState()
        self._paint(_bars(interaction="static"), state, fake)
        assert PlotViewport(state, "p").y_range((0.0, 9.0)) == (0.0, 9.0)


class TestPlotFlags:
    @staticmethod
    def _paint(elem: PlotElement) -> None:
        factory = MagicMock()
        factory.widget_state = WidgetState()
        factory.plots.bars.plot = MagicMock()
        ImGuiPlotRenderer(elem, factory)._paint_widget()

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
