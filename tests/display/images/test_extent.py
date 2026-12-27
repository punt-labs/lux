"""Extent: fitting inside a room, scaling, and the unknown size."""

from __future__ import annotations

import pytest

from punt_lux.display.images.extent import Extent


@pytest.mark.parametrize(
    ("room", "scale"),
    [((50, 100), 0.5), ((200, 25), 0.5), ((900, 900), 1.0)],
)
def test_the_fit_scale_is_the_tighter_side_and_never_enlarges(
    room: tuple[float, float], scale: float
) -> None:
    assert Extent(100, 50).fit_scale(Extent(*room)) == scale


def test_scaling_keeps_the_shape() -> None:
    assert Extent(100, 50).scaled(0.5) == Extent(50, 25)


@pytest.mark.parametrize("extent", [Extent.unknown(), Extent(10, 0), Extent(0, 10)])
def test_an_extent_with_nothing_on_a_side_is_false(extent: Extent) -> None:
    assert not extent
