"""PlotAxis and static interaction -- the chart-readability fields on ``plot``."""

from __future__ import annotations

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


class TestAxisTicks:
    def test_integer_ticks_are_whole_numbers_inside_the_range(self) -> None:
        assert PlotAxis(integer_ticks=True).tick_values(-0.1, 3.2) == (
            0.0,
            1.0,
            2.0,
            3.0,
        )

    def test_integer_ticks_thin_out_on_a_wide_range(self) -> None:
        ticks = PlotAxis(integer_ticks=True).tick_values(0.0, 100.0)
        assert len(ticks) <= 11
        assert all(t == int(t) for t in ticks)

    def test_category_ticks_sit_on_the_slot_indices(self) -> None:
        axis = PlotAxis(categories=("a", "b"))
        assert axis.tick_values(0.0, 1.0) == (0.0, 1.0)

    def test_default_axis_sets_no_explicit_ticks(self) -> None:
        assert PlotAxis().has_explicit_ticks is False

    def test_integer_axis_has_explicit_ticks(self) -> None:
        assert PlotAxis(integer_ticks=True).has_explicit_ticks is True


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
