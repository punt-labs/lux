"""A canvas checks its own values and changes by copy."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from punt_lux.wire.model.elements.draw_canvas import DrawCanvas
from punt_lux.wire.model.elements.draw_region import DrawRegion
from punt_lux.wire.model.elements.draw_values import Point2
from punt_lux.wire.model.patch_value_error import PatchValueError

_CANVAS = DrawCanvas(200, 100, "#101010", "left")


@pytest.mark.parametrize(
    ("patch", "value", "changed"),
    [
        (DrawCanvas.with_width, 640, DrawCanvas(640, 100, "#101010", "left")),
        (DrawCanvas.with_height, 480, DrawCanvas(200, 480, "#101010", "left")),
        (DrawCanvas.with_bg_color, None, DrawCanvas(200, 100, None, "left")),
        (DrawCanvas.with_align, "center", DrawCanvas(200, 100, "#101010", "center")),
    ],
)
def test_a_patch_returns_a_changed_copy(
    patch: Callable[[DrawCanvas, object], DrawCanvas],
    value: object,
    changed: DrawCanvas,
) -> None:
    assert patch(_CANVAS, value) == changed
    assert DrawCanvas(200, 100, "#101010", "left") == _CANVAS


@pytest.mark.parametrize(
    ("patch", "value", "message"),
    [
        (DrawCanvas.with_width, "wide", "width must be an int, got str"),
        (DrawCanvas.with_height, True, "height must be an int, got bool"),
        (DrawCanvas.with_bg_color, 7, "bg_color must be str or None, got int"),
        (DrawCanvas.with_bg_color, "#fff", "hex string"),
        (DrawCanvas.with_align, "middle", "align must be one of"),
    ],
)
def test_a_patch_refuses_a_bad_value(
    patch: Callable[[DrawCanvas, object], DrawCanvas], value: object, message: str
) -> None:
    with pytest.raises(PatchValueError, match=message):
        patch(_CANVAS, value)


def test_a_canvas_is_not_made_with_a_bad_fill() -> None:
    with pytest.raises(PatchValueError, match="hex string"):
        DrawCanvas(200, 100, "red", "left")


@pytest.mark.parametrize(("right", "held"), [(200, True), (201, False)])
def test_a_canvas_holds_only_a_region_wholly_on_it(right: int, held: bool) -> None:
    region = DrawRegion("edge", Point2(0, 0), Point2(right, 100))
    assert _CANVAS.holds(region) is held
