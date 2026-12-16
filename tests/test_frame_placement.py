"""FramePlacement — a frozen value carrying the fit-all state for one render pass."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from punt_lux.display.content_fits import ContentFits
from punt_lux.display.frame_placement import FramePlacement


def test_frame_placement_holds_its_fields() -> None:
    placement = FramePlacement(
        fitting=True,
        tile_layout={"f1": (0.0, 0.0, 100.0, 100.0)},
        max_size=(1.0, 2.0),
        fits=ContentFits(),
        frames=(),
    )
    assert placement.fitting is True
    assert placement.tile_layout == {"f1": (0.0, 0.0, 100.0, 100.0)}
    assert placement.max_size == (1.0, 2.0)


def test_frame_placement_is_frozen() -> None:
    placement = FramePlacement(
        fitting=False,
        tile_layout={},
        max_size=(1.0, 2.0),
        fits=ContentFits(),
        frames=(),
    )
    with pytest.raises(AttributeError):
        placement.fitting = True  # type: ignore[misc]


def test_a_pass_opens_frames_at_three_quarters_of_the_region_at_most() -> None:
    region = SimpleNamespace(x=2000.0, y=1000.0)

    placement = FramePlacement.for_pass(
        region, fitting=False, frames=(), fits=ContentFits(), imgui=SimpleNamespace()
    )

    assert placement.max_size == (1500.0, 750.0)


def test_a_pass_never_caps_a_frame_below_the_floor() -> None:
    region = SimpleNamespace(x=100.0, y=100.0)

    placement = FramePlacement.for_pass(
        region, fitting=False, frames=(), fits=ContentFits(), imgui=SimpleNamespace()
    )

    assert placement.max_size == (400.0, 300.0)
