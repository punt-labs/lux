"""Unit tests for the plot axis limit strategies, patch decoder and rules."""

from __future__ import annotations

import pytest

from punt_lux.wire.model.elements.plot_axis import PlotAxis
from punt_lux.wire.model.elements.plot_axis_limits import (
    CategoricalLimits,
    PaddedLimits,
    ZeroAnchoredLimits,
)
from punt_lux.wire.model.elements.plot_axis_patch import AxisPatch
from punt_lux.wire.model.elements.plot_axis_rules import (
    CategoryCount,
    CategorySlots,
    WholeNumbers,
)
from punt_lux.wire.model.elements.plot_view import PlotView


def test_categorical_limits_ignore_the_data() -> None:
    assert CategoricalLimits(3).span(10.0, 99.0) == (-0.5, 2.5)


def test_padded_limits_pad_by_the_range() -> None:
    assert PaddedLimits(0.1).span(0.0, 10.0) == (-1.0, 11.0)


def test_padded_limits_pad_a_small_flat_extent_by_the_padding() -> None:
    assert PaddedLimits(0.1).span(0.5, 0.5) == (0.4, 0.6)


def test_padded_limits_pad_a_flat_extent_in_proportion_to_its_value() -> None:
    assert PaddedLimits(0.1).span(5.0, 5.0) == (4.5, 5.5)


def test_zero_anchored_keeps_a_zero_floor() -> None:
    assert ZeroAnchoredLimits(0.1).span(0.0, 10.0) == (0.0, 11.0)


def test_zero_anchored_keeps_a_zero_ceiling() -> None:
    assert ZeroAnchoredLimits(0.1).span(-10.0, 0.0) == (-11.0, 0.0)


def test_zero_anchored_pads_both_sides_away_from_zero() -> None:
    assert ZeroAnchoredLimits(0.1).span(2.0, 12.0) == (1.0, 13.0)


def test_zero_anchored_flat_zero_pads_the_top() -> None:
    assert ZeroAnchoredLimits(0.1).span(0.0, 0.0) == (0.0, 0.1)


def test_patch_replaces_named_keys_and_keeps_the_rest() -> None:
    axis = PlotAxis(integer_ticks=True)
    patched = AxisPatch("x_axis").apply(axis, {"padding": 0.2})
    assert (patched.integer_ticks, patched.padding) == (True, 0.2)


def test_patch_rejects_unknown_keys() -> None:
    with pytest.raises(ValueError, match=r"x_axis has unknown key\(s\) \['bogus'\]"):
        AxisPatch("x_axis").apply(PlotAxis(), {"bogus": 1})


def test_patch_rejects_a_non_mapping() -> None:
    with pytest.raises(ValueError, match="x_axis must be a mapping; got list"):
        AxisPatch("x_axis").apply(PlotAxis(), [])


def test_patch_names_the_bad_field() -> None:
    with pytest.raises(ValueError, match=r"y_axis\.padding must be a non-negative"):
        AxisPatch("y_axis").apply(PlotAxis(), {"padding": -1})


def test_category_count_rule_flags_extra_points() -> None:
    axis = PlotAxis(categories=("a", "b"))
    assert CategoryCount().faults(axis, (0.0, 1.0, 1.0)) == (
        "has 3 points but the axis names 2 categories",
    )


def test_category_slots_rule_flags_a_fractional_slot() -> None:
    axis = PlotAxis(categories=("a", "b"))
    assert CategorySlots().faults(axis, (0.5,)) == ("values must be slot indices 0..1",)


def test_whole_numbers_rule_flags_fractions() -> None:
    axis = PlotAxis(integer_ticks=True)
    assert WholeNumbers().faults(axis, (1.0, 2.5)) == (
        "integer_ticks needs whole-number values",
    )


def test_rules_pass_clean_data() -> None:
    axis = PlotAxis(categories=("a", "b"), integer_ticks=True)
    assert axis.data_faults((0.0, 1.0)) == ()


def test_view_decodes_width_before_interaction() -> None:
    with pytest.raises(ValueError, match="width"):
        PlotView.from_wire({"width": "wide", "interaction": "bogus"})
