"""Padding — one wire number decoded to a finite, non-negative fraction."""

from __future__ import annotations

import pytest

from punt_lux.wire.model.elements.plot_padding import Padding


class TestPaddingFromWire:
    @pytest.mark.parametrize(("raw", "value"), [(0, 0.0), (1, 1.0), (0.25, 0.25)])
    def test_a_non_negative_number_decodes(self, raw: float, value: float) -> None:
        assert Padding.from_wire(raw, "x_axis.padding").value == value

    @pytest.mark.parametrize(
        "raw", [-1, "a", True, None, float("nan"), float("inf"), 10**400]
    )
    def test_anything_else_names_the_field(self, raw: object) -> None:
        with pytest.raises(ValueError, match=r"x_axis\.padding must be"):
            Padding.from_wire(raw, "x_axis.padding")
