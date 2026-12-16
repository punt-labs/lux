"""PlotAxis and static interaction -- the chart-readability fields on ``plot``."""

from __future__ import annotations

import math

import pytest

from punt_lux.wire.model.elements import PlotElement
from punt_lux.wire.model.elements.plot_axis import PlotAxis
from punt_lux.wire.model.elements.plot_bounds import PlotBounds
from punt_lux.wire.model.elements.plot_series import PlotSeries


class TestAxisLimits:
    def test_limits_pad_the_data_range_so_lines_clear_the_edges(self) -> None:
        assert PlotAxis(padding=0.1).limits(0.0, 10.0) == (-1.0, 11.0)

    def test_a_single_value_still_gets_a_visible_range(self) -> None:
        lo, hi = PlotAxis().limits(5.0, 5.0)
        assert lo < 5.0 < hi

    def test_categories_fix_the_limits_to_half_a_slot_each_side(self) -> None:
        assert PlotAxis(categories=("a", "b", "c")).limits(0.0, 2.0) == (-0.5, 2.5)


class TestAnchoredLimits:
    def test_non_negative_bars_start_exactly_at_zero(self) -> None:
        axis = PlotAxis(padding=0.1)
        assert axis.limits(0.0, 10.0, anchored_at_zero=True) == (0.0, 11.0)

    def test_all_negative_bars_end_exactly_at_zero(self) -> None:
        axis = PlotAxis(padding=0.1)
        assert axis.limits(-10.0, 0.0, anchored_at_zero=True) == (-11.0, 0.0)

    def test_bars_spanning_zero_pad_both_sides(self) -> None:
        axis = PlotAxis(padding=0.1)
        assert axis.limits(-10.0, 10.0, anchored_at_zero=True) == (-12.0, 12.0)


class TestAxisTicks:
    def test_integer_ticks_use_a_round_step(self) -> None:
        ticks = PlotAxis(integer_ticks=True).tick_values(-20.0, 433.0)
        assert ticks == (0.0, 100.0, 200.0, 300.0, 400.0)

    def test_integer_ticks_step_is_one_two_or_five_times_a_power_of_ten(self) -> None:
        ticks = PlotAxis(integer_ticks=True).tick_values(0.0, 37.0)
        assert ticks == (0.0, 5.0, 10.0, 15.0, 20.0, 25.0, 30.0, 35.0)

    @pytest.mark.parametrize("hi", [1, 3, 7, 12, 47, 433, 9000, 123456])
    def test_integer_tick_count_stays_bounded(self, hi: int) -> None:
        ticks = PlotAxis(integer_ticks=True).tick_values(0.0, float(hi))
        assert len(ticks) <= 10

    def test_integer_ticks_are_whole_numbers_inside_the_range(self) -> None:
        assert PlotAxis(integer_ticks=True).tick_values(-0.1, 3.2) == (
            0.0,
            1.0,
            2.0,
            3.0,
        )

    def test_the_skill_bar_example_gets_zero_based_round_ticks(self) -> None:
        axis = PlotAxis(integer_ticks=True)
        lo, hi = axis.limits(0.0, 412.0, anchored_at_zero=True)
        ticks = axis.tick_values(lo, hi)
        step = ticks[1] - ticks[0]
        assert 0.0 in ticks
        assert all(t >= 0 for t in ticks)
        assert step in {m * 10**k for m in (1, 2, 5) for k in range(4)}

    def test_category_ticks_sit_on_the_slot_indices(self) -> None:
        axis = PlotAxis(categories=("a", "b"))
        assert axis.tick_values(0.0, 1.0) == (0.0, 1.0)

    def test_default_axis_sets_no_explicit_ticks(self) -> None:
        assert PlotAxis().has_explicit_ticks is False

    def test_an_integer_axis_has_explicit_ticks(self) -> None:
        assert PlotAxis(integer_ticks=True).has_explicit_ticks

    def test_a_static_plot_pins_every_axis(self) -> None:
        assert PlotAxis().is_pinned(is_static=True)

    def test_an_interactive_numeric_axis_is_not_pinned(self) -> None:
        assert not PlotAxis().is_pinned(is_static=False)

    def test_a_category_axis_is_pinned_even_when_interactive(self) -> None:
        assert PlotAxis(categories=("a", "b")).is_pinned(is_static=False)

    def test_a_category_axis_has_explicit_ticks(self) -> None:
        assert PlotAxis(categories=("a",)).has_explicit_ticks

    def test_a_range_holding_no_whole_number_has_no_ticks(self) -> None:
        assert PlotAxis(integer_ticks=True).tick_values(1.2, 1.8) == ()

    def test_a_narrow_range_ticks_each_whole_number_inside_it(self) -> None:
        assert PlotAxis(integer_ticks=True).tick_values(1.2, 3.8) == (2.0, 3.0)


class TestAxisWire:
    def test_roundtrip(self) -> None:
        axis = PlotAxis(categories=("x", "y"), integer_ticks=True, padding=0.2)
        assert PlotAxis.from_wire(axis.to_dict(), "x_axis") == axis

    def test_absent_fields_take_defaults(self) -> None:
        assert PlotAxis.from_wire({}, "x_axis") == PlotAxis()

    @pytest.mark.parametrize(
        ("raw", "match"),
        [
            ({"categories": "abc"}, r"x_axis.categories must be a list"),
            ({"categories": [1]}, r"x_axis.categories\[0\] must be a string"),
            ({"integer_ticks": "yes"}, r"x_axis.integer_ticks must be a bool"),
            ({"padding": -1}, r"x_axis.padding must be a non-negative number"),
            ({"padding": "a"}, r"x_axis.padding must be a non-negative number"),
        ],
    )
    def test_malformed_axis_is_rejected(
        self, raw: dict[str, object], match: str
    ) -> None:
        with pytest.raises(ValueError, match=match):
            PlotAxis.from_wire(raw, "x_axis")

    def test_non_mapping_axis_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="x_axis must be a mapping"):
            PlotAxis.from_wire([], "x_axis")


class TestPlotFields:
    def test_axes_and_interaction_roundtrip_through_the_wire(self) -> None:
        plot = PlotElement(
            id="p",
            x_axis=PlotAxis(categories=("a", "b")),
            y_axis=PlotAxis(integer_ticks=True),
            interaction="static",
            series=(PlotSeries("n", "bar", (0.0, 1.0), (2.0, 3.0)),),
        )
        restored = PlotElement.from_dict(plot.to_dict())
        assert restored.view.x_axis.categories == ("a", "b")
        assert restored.view.y_axis.integer_ticks is True
        assert restored.view.interaction == "static"

    def test_defaults_are_interactive_with_padding(self) -> None:
        plot = PlotElement.from_dict({"kind": "plot", "id": "p"})
        assert plot.view.interaction == "interactive"
        assert plot.view.x_axis == PlotAxis()

    def test_unknown_interaction_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="interaction"):
            PlotElement.from_dict({"kind": "plot", "id": "p", "interaction": "frozen"})

    def test_resolved_props_report_the_new_fields(self) -> None:
        props = PlotElement(id="p", interaction="static").resolved_props()
        assert props["interaction"] == "static"
        assert props["x_axis"] == PlotAxis().to_dict()

    def test_patch_replaces_interaction(self) -> None:
        plot = PlotElement(id="p")
        plot.apply_patch({"interaction": "static"})
        assert plot.view.interaction == "static"

    def test_patch_replaces_an_axis(self) -> None:
        plot = PlotElement(id="p")
        plot.apply_patch({"y_axis": {"integer_ticks": True}})
        assert plot.view.y_axis.integer_ticks is True


class TestDataBounds:
    def test_bounds_span_every_plottable_series(self) -> None:
        plot = PlotElement(
            id="p",
            series=(
                PlotSeries("a", "line", (1.0, 4.0), (2.0, 9.0)),
                PlotSeries("b", "scatter", (-2.0,), (5.0,)),
            ),
        )
        assert PlotBounds.of_x(plot.series) == PlotBounds(-2.0, 4.0)
        assert PlotBounds.of_y(plot.series) == PlotBounds(2.0, 9.0)

    def test_bar_bounds_include_the_zero_baseline_and_half_a_slot(self) -> None:
        plot = PlotElement(
            id="p", series=(PlotSeries("n", "bar", (0.0, 1.0), (3.0, 5.0)),)
        )
        assert PlotBounds.of_y(plot.series) == PlotBounds(0.0, 5.0)
        assert PlotBounds.of_x(plot.series) == PlotBounds(-0.5, 1.5)

    def test_no_data_gives_the_unit_range(self) -> None:
        assert PlotBounds.of_x(()) == PlotBounds(0.0, 1.0)

    def test_omitted_bar_x_defaults_to_the_index_ramp(self) -> None:
        plot = PlotElement.from_dict(
            {
                "kind": "plot",
                "id": "p",
                "series": [{"label": "n", "type": "bar", "y": [3, 4, 5]}],
            }
        )
        assert plot.series[0].x == (0.0, 1.0, 2.0)


class TestPlotViewSize:
    def test_size_roundtrips_through_the_wire(self) -> None:
        plot = PlotElement(id="p", width=500.0, height=400.0)
        restored = PlotElement.from_dict(plot.to_dict())
        assert (restored.view.width, restored.view.height) == (500.0, 400.0)

    def test_patch_replaces_the_size(self) -> None:
        plot = PlotElement(id="p")
        plot.apply_patch({"width": 320, "height": 200})
        assert (plot.view.width, plot.view.height) == (320.0, 200.0)

    def test_a_non_numeric_size_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="width"):
            PlotElement.from_dict({"kind": "plot", "id": "p", "width": "wide"})


class TestStrictWire:
    def test_unknown_axis_keys_are_rejected(self) -> None:
        with pytest.raises(ValueError, match=r"x_axis has unknown key.*integer_tick"):
            PlotAxis.from_wire({"integer_tick": True}, "x_axis")

    @pytest.mark.parametrize("bad", [float("nan"), float("inf")])
    def test_non_finite_padding_is_rejected(self, bad: float) -> None:
        with pytest.raises(ValueError, match="padding"):
            PlotAxis.from_wire({"padding": bad}, "x_axis")

    def test_oversized_integer_padding_is_a_padding_error_on_decode(self) -> None:
        with pytest.raises(ValueError, match=r"x_axis\.padding must be"):
            PlotAxis.from_wire({"padding": 10**400}, "x_axis")

    def test_an_oversized_integer_padding_error_does_not_echo_every_digit(self) -> None:
        with pytest.raises(ValueError, match=r"x_axis\.padding must be") as caught:
            PlotAxis.from_wire({"padding": 10**400}, "x_axis")
        assert len(str(caught.value)) < 200

    def test_oversized_integer_padding_is_a_padding_error_on_patch(self) -> None:
        plot = PlotElement(id="p")
        with pytest.raises(ValueError, match=r"x_axis\.padding must be"):
            plot.apply_patch({"x_axis": {"padding": 10**400}})

    @pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
    def test_non_finite_series_values_are_rejected(self, bad: float) -> None:
        with pytest.raises(ValueError, match=r"series\[0\].y\[1\]"):
            PlotElement.from_dict(
                {
                    "kind": "plot",
                    "id": "p",
                    "series": [
                        {"label": "n", "type": "line", "x": [1, 2], "y": [1, bad]}
                    ],
                }
            )

    def test_an_omitted_line_x_is_a_ragged_series_error(self) -> None:
        plot = PlotElement.from_dict(
            {
                "kind": "plot",
                "id": "p",
                "series": [{"label": "n", "type": "line", "y": [1, 2]}],
            }
        )
        assert "x has 0 points, y has 2" in plot.validate()[0].message


class TestPatchMergesAxisKeys:
    def test_patching_one_key_keeps_the_others(self) -> None:
        plot = PlotElement(id="p", x_axis=PlotAxis(categories=("a", "b")))
        plot.apply_patch({"x_axis": {"integer_ticks": True}})
        assert plot.view.x_axis.categories == ("a", "b")
        assert plot.view.x_axis.integer_ticks is True

    def test_a_patch_with_an_unknown_key_is_rejected(self) -> None:
        plot = PlotElement(id="p")
        with pytest.raises(ValueError, match="unknown key"):
            plot.apply_patch({"y_axis": {"category": ["a"]}})


def _errors(plot: PlotElement) -> list[str]:
    return [e.message for e in plot.validate()]


_PLAIN_AXIS = PlotAxis()


class TestSingleBarSeries:
    @staticmethod
    def _plot(*types: str) -> PlotElement:
        return PlotElement(
            id="p",
            series=tuple(
                PlotSeries(f"s{i}", "bar" if t == "bar" else "line", (0.0,), (1.0,))
                for i, t in enumerate(types)
            ),
        )

    def test_a_second_bar_series_is_refused_by_name(self) -> None:
        expected = (
            "series[1] 's1': a plot draws one bar series;"
            " series[0] is already a bar series"
        )
        assert _errors(self._plot("bar", "bar")) == [expected]

    def test_one_bar_series_beside_a_line_is_valid(self) -> None:
        assert _errors(self._plot("bar", "line")) == []

    def test_a_series_patch_with_two_bar_series_is_refused(self) -> None:
        plot = self._plot("bar")
        series = [{"label": n, "type": "bar", "y": [1]} for n in ("a", "b")]
        with pytest.raises(ValueError, match="one bar series"):
            plot.apply_patch({"series": series})


class TestFlatLimits:
    def test_a_large_flat_value_is_padded_in_proportion_to_its_magnitude(self) -> None:
        lo, hi = PlotAxis().limits(1.7e18, 1.7e18)
        assert lo < 1.7e18 < hi

    def test_a_small_flat_value_is_padded_by_the_padding_itself(self) -> None:
        assert PlotAxis(padding=0.1).limits(0.5, 0.5) == (0.4, 0.6)

    def test_zero_padding_leaves_a_flat_value_no_extent(self) -> None:
        lo, hi = PlotAxis(padding=0.0).limits(1.7e18, 1.7e18)
        assert lo == hi


class TestPaddingIsValidatedAtConstruction:
    @pytest.mark.parametrize("padding", [-0.5, -0.05, float("nan"), float("inf")])
    def test_a_padding_outside_zero_to_finite_is_refused(self, padding: float) -> None:
        with pytest.raises(ValueError, match=r"padding.*non-negative number"):
            PlotAxis(padding=padding)

    def test_a_negative_padding_on_flat_data_is_refused_on_decode(self) -> None:
        wire = {
            "kind": "plot",
            "id": "p",
            "y_axis": {"padding": -0.05},
            "series": [{"label": "s", "type": "line", "x": [0, 1], "y": [2.0, 2.0]}],
        }
        with pytest.raises(ValueError, match=r"y_axis\.padding must be a non-negative"):
            PlotElement.from_dict(wire)

    def test_a_negative_padding_on_flat_data_is_refused_on_patch(self) -> None:
        plot = PlotElement(
            id="p", series=(PlotSeries("s", "line", (0.0, 1.0), (2.0, 2.0)),)
        )
        with pytest.raises(ValueError, match=r"y_axis\.padding must be a non-negative"):
            plot.apply_patch({"y_axis": {"padding": -0.05}})
        assert _errors(plot) == []

    def test_a_negative_padding_on_flat_data_is_refused_at_construction(self) -> None:
        with pytest.raises(ValueError, match=r"padding.*non-negative number"):
            PlotElement(
                id="p",
                y_axis=PlotAxis(padding=-0.05),
                series=(PlotSeries("s", "line", (0.0, 1.0), (2.0, 2.0)),),
            )

    def test_a_negative_zero_padding_reads_back_as_zero(self) -> None:
        axis = PlotAxis.from_wire({"padding": -0.0}, "x_axis")
        assert math.copysign(1.0, axis.padding) == 1.0

    def test_a_negative_zero_padding_is_held_and_sent_as_zero(self) -> None:
        axis = PlotAxis(padding=-0.0)
        assert (math.copysign(1.0, axis.padding), axis.to_dict()["padding"]) == (
            1.0,
            0.0,
        )

    def test_zero_and_a_whole_number_padding_are_accepted(self) -> None:
        assert (PlotAxis(padding=0.0).padding, PlotAxis(padding=2).padding) == (0, 2)


class TestTickValuesOverflow:
    def test_a_span_that_overflows_has_no_ticks(self) -> None:
        axis = PlotAxis(integer_ticks=True)
        assert axis.tick_values(-1.7e308, 1.7e308) == ()

    def test_a_non_finite_bound_has_no_ticks(self) -> None:
        assert PlotAxis(integer_ticks=True).tick_values(0.0, float("inf")) == ()


def _too_small(name: str, padding: str, value: str) -> str:
    return (
        f"{name}_axis.padding {padding} is too small to give the flat {name} "
        f"range at {value} an extent"
    )


def _flat_message(name: str) -> str:
    return (
        f"{name}_axis.padding 0 leaves the flat {name} range no extent; "
        "give the axis a padding above 0"
    )


class TestFiniteExtent:
    """A plot whose limits overflow is refused before it can reach the paint."""

    @staticmethod
    def _line(
        *,
        y: tuple[float, ...],
        x_axis: PlotAxis = _PLAIN_AXIS,
        y_axis: PlotAxis = _PLAIN_AXIS,
    ) -> PlotElement:
        return PlotElement(
            id="p",
            series=(PlotSeries("s", "line", (0.0, 1.0), y),),
            x_axis=x_axis,
            y_axis=y_axis,
        )

    def test_a_coordinate_span_that_overflows_is_refused(self) -> None:
        plot = self._line(y=(-1e308, 1e308), y_axis=PlotAxis(integer_ticks=True))
        assert _errors(plot) == ["y values span a range too wide to plot"]

    def test_padding_that_overflows_the_limits_is_refused(self) -> None:
        plot = self._line(y=(0.0, 1e300), y_axis=PlotAxis(padding=1e300))
        assert _errors(plot) == ["y_axis.padding is too large for the y range"]

    def test_x_padding_overflow_names_the_x_axis(self) -> None:
        plot = self._line(y=(0.0, 1.0), x_axis=PlotAxis(padding=1e308))
        assert _errors(plot) == ["x_axis.padding is too large for the x range"]

    def test_a_patch_that_overflows_is_refused_and_rolled_back(self) -> None:
        plot = self._line(y=(0.0, 1e300))
        with pytest.raises(ValueError, match=r"y_axis\.padding is too large"):
            plot.apply_patch({"y_axis": {"padding": 1e300}})
        assert plot.view.y_axis.padding == PlotAxis().padding

    def test_a_series_patch_that_overflows_is_refused(self) -> None:
        plot = self._line(y=(0.0, 1.0))
        series = [{"label": "s", "type": "line", "x": [0, 1], "y": [-1e308, 1e308]}]
        with pytest.raises(ValueError, match="y values span a range too wide"):
            plot.apply_patch({"series": series})

    def test_flat_y_data_with_no_padding_is_refused(self) -> None:
        plot = self._line(y=(2.0, 2.0), y_axis=PlotAxis(padding=0.0))
        assert _errors(plot) == [_flat_message("y")]

    def test_a_padding_too_small_to_move_the_value_names_the_padding(self) -> None:
        plot = self._line(y=(1.0, 1.0), y_axis=PlotAxis(padding=1e-17))
        assert _errors(plot) == [_too_small("y", "1e-17", "1.0")]

    def test_a_padding_too_small_for_a_large_value_names_the_value(self) -> None:
        plot = self._line(y=(1e18, 1e18), y_axis=PlotAxis(padding=1e-20))
        assert _errors(plot) == [_too_small("y", "1e-20", "1e+18")]

    def test_flat_x_data_with_no_padding_names_the_x_axis(self) -> None:
        plot = PlotElement(
            id="p",
            series=(PlotSeries("s", "line", (3.0, 3.0), (0.0, 1.0)),),
            x_axis=PlotAxis(padding=0.0),
        )
        assert _errors(plot) == [_flat_message("x")]

    def test_flat_data_at_large_magnitude_is_valid_with_default_padding(self) -> None:
        plot = PlotElement(
            id="p",
            series=(PlotSeries("n", "scatter", (1.7e18, 1.7e18), (3.0, 3.0)),),
        )
        assert _errors(plot) == []

    def test_flat_y_data_at_1e17_is_valid_with_default_padding(self) -> None:
        assert _errors(self._line(y=(1e17, 1e17))) == []

    def test_flat_data_at_a_tiny_value_is_valid_with_default_padding(self) -> None:
        assert _errors(self._line(y=(1e-300, 1e-300))) == []

    def test_flat_data_with_padding_is_valid(self) -> None:
        assert _errors(self._line(y=(2.0, 2.0))) == []

    def test_a_patch_to_zero_padding_on_flat_data_is_refused(self) -> None:
        plot = self._line(y=(2.0, 2.0))
        with pytest.raises(ValueError, match=r"y_axis\.padding 0 leaves"):
            plot.apply_patch({"y_axis": {"padding": 0}})

    def test_ordinary_large_values_are_valid(self) -> None:
        assert _errors(self._line(y=(0.0, 1e200))) == []


class TestAxisAgainstSeries:
    def _bars(
        self, x: tuple[float, ...], y: tuple[float, ...], cats: tuple[str, ...]
    ) -> PlotElement:
        return PlotElement(
            id="p",
            x_axis=PlotAxis(categories=cats),
            series=(PlotSeries("tests", "bar", x, y),),
        )

    def test_matching_categories_and_bars_are_valid(self) -> None:
        assert _errors(self._bars((0.0, 1.0), (3.0, 4.0), ("a", "b"))) == []

    def test_more_bars_than_categories_names_the_series(self) -> None:
        errors = _errors(self._bars((0.0, 1.0, 2.0), (1.0, 2.0, 3.0), ("a", "b")))
        assert any(
            "'tests'" in e and "3 points" in e and "2 categories" in e for e in errors
        )

    def test_one_based_x_with_categories_is_rejected(self) -> None:
        errors = _errors(self._bars((1.0, 2.0, 3.0), (1.0, 2.0, 3.0), ("a", "b", "c")))
        assert any("'tests'" in e and "slot" in e for e in errors)

    def test_fractional_x_with_categories_is_rejected(self) -> None:
        errors = _errors(self._bars((0.5, 1.0), (1.0, 2.0), ("a", "b")))
        assert any("slot" in e for e in errors)

    def test_y_axis_categories_on_a_bar_chart_are_rejected(self) -> None:
        plot = PlotElement(
            id="p",
            y_axis=PlotAxis(categories=("a", "b")),
            series=(PlotSeries("tests", "bar", (0.0, 1.0), (0.0, 1.0)),),
        )
        assert any("y_axis.categories" in e and "bar" in e for e in _errors(plot))

    def test_integer_ticks_on_fractional_data_name_the_series(self) -> None:
        plot = PlotElement(
            id="p",
            y_axis=PlotAxis(integer_ticks=True),
            series=(PlotSeries("ratio", "line", (0.0, 1.0), (0.5, 1.5)),),
        )
        assert any("'ratio'" in e and "whole" in e for e in _errors(plot))

    def test_integer_ticks_on_whole_data_are_valid(self) -> None:
        plot = PlotElement(
            id="p",
            y_axis=PlotAxis(integer_ticks=True),
            series=(PlotSeries("n", "line", (0.0, 1.0), (2.0, 3.0)),),
        )
        assert _errors(plot) == []


class TestCategoricalYAxis:
    """On a category ``y_axis`` the ``y`` values are the slot indices."""

    @staticmethod
    def _plot(y: tuple[float, ...]) -> PlotElement:
        return PlotElement(
            id="p",
            series=(PlotSeries("s", "line", (0.0, 1.0), y),),
            y_axis=PlotAxis(categories=("a", "b")),
        )

    def test_y_values_that_are_not_slot_indices_are_refused(self) -> None:
        assert _errors(self._plot((0.5, 7.0))) == [
            "series[0] 's': y values must be slot indices 0..1"
        ]

    def test_y_values_that_are_slot_indices_are_accepted(self) -> None:
        assert _errors(self._plot((0.0, 1.0))) == []
