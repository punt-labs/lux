"""A canvas and a sized button grow as one whole with the interface's text."""

from __future__ import annotations

from collections.abc import Iterator
from itertools import groupby
from unittest.mock import MagicMock

import pytest
from imgui_bundle import imgui

from punt_lux.display.renderers.button_renderer import ButtonRenderer
from punt_lux.display.renderers.draw_element_renderer import DrawElementRenderer
from punt_lux.display.theme.scale import Scale
from punt_lux.wire.model.elements.button import ButtonElement
from punt_lux.wire.model.elements.draw import DrawElement
from punt_lux.wire.model.interaction import ValueChanged

_FACTORS = [1.0, 1.37, 2.0]


@pytest.fixture
def context() -> Iterator[None]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(1200, 900)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    try:
        yield
    finally:
        imgui.destroy_context()


@pytest.fixture(params=_FACTORS)
def factor(request: pytest.FixtureRequest) -> Iterator[float]:
    with Scale.at(request.param):
        yield request.param


def _paint(
    element: DrawElement | ButtonElement,
) -> tuple[tuple[float, float], tuple[float, float]]:
    """Paint one frame; return the corner and the size the last item reserved."""
    imgui.new_frame()
    imgui.set_next_window_pos(imgui.ImVec2(0, 0))
    imgui.set_next_window_size(imgui.ImVec2(1000, 800))
    imgui.begin("game")
    corner = imgui.get_cursor_screen_pos()
    if isinstance(element, DrawElement):
        DrawElementRenderer().render(element)
    else:
        ButtonRenderer().render(element)
    size = imgui.get_item_rect_size()
    imgui.end()
    imgui.end_frame()
    return (corner.x, corner.y), (size.x, size.y)


def _board() -> DrawElement:
    return DrawElement.from_dict(
        {
            "id": "board",
            "width": 201,
            "height": 101,
            "handlers": [{"event": "click", "factory": "noop"}],
            "regions": [
                {"id": "left", "min": [3, 3], "max": [101, 99]},
                {"id": "right", "min": [101, 3], "max": [199, 99]},
            ],
        }
    )


def _clicks_at(canvas: DrawElement, points: list[tuple[float, float]]) -> list[object]:
    """Click each screen point and return what each click selected."""
    chosen: list[object] = []
    canvas.add_handler(ValueChanged, lambda event: chosen.append(event.value))
    _paint(canvas)
    io = imgui.get_io()
    for x, y in points:
        io.add_mouse_pos_event(x, y)
        _paint(canvas)
        for down in (True, False):
            io.add_mouse_button_event(0, down)
            _paint(canvas)
    return chosen


def test_the_canvas_reserves_its_scaled_size(context: None, factor: float) -> None:
    _, size = _paint(_board())
    assert size == pytest.approx((201 * factor, 101 * factor), abs=1.0)


def test_a_click_at_a_scaled_centre_selects_that_region(
    context: None, factor: float
) -> None:
    canvas = _board()
    (x, y), _ = _paint(canvas)
    centres = [(x + cx * factor, y + 51 * factor) for cx in (52, 150)]
    assert _clicks_at(canvas, centres) == ["left", "right"]


def test_regions_sharing_an_edge_leave_no_dead_pixel(
    context: None, factor: float
) -> None:
    canvas = _board()
    (x, y), _ = _paint(canvas)
    edge = int(x + 101 * factor)
    pixels = [(float(px), y + 51 * factor) for px in range(edge - 3, edge + 4)]
    chosen = _clicks_at(canvas, pixels)
    assert len(chosen) == len(pixels)
    # Every pixel selects, and the choice changes only once, at the edge.
    assert [name for name, _ in groupby(chosen)] == ["left", "right"]


def test_a_sized_button_grows_with_the_text(context: None, factor: float) -> None:
    button = ButtonElement(id="go", label="Go", width=104, height=32)
    _, size = _paint(button)
    assert size == (Scale.px(104), Scale.px(32))


def test_drawn_shapes_scale_with_their_regions(
    monkeypatch: pytest.MonkeyPatch, factor: float
) -> None:
    fake = MagicMock()
    fake.get_cursor_screen_pos.return_value = imgui.ImVec2(10, 20)
    fake.get_color_u32.return_value = 1
    monkeypatch.setattr("punt_lux.display.renderers.draw_element_renderer.imgui", fake)
    canvas = DrawElement.from_dict(
        {
            "id": "c",
            "commands": [
                {"cmd": "rect", "min": [4, 6], "max": [40, 60], "rounding": 3},
                {"cmd": "circle", "center": [50, 50], "radius": 8, "thickness": 2},
                {"cmd": "text", "pos": [30, 40], "text": "hi"},
            ],
        }
    )

    DrawElementRenderer().render(canvas)

    draws = fake.get_window_draw_list.return_value
    rect = draws.add_rect.call_args
    circle = draws.add_circle.call_args
    low = rect.args[0]
    measured = (
        low.x,
        low.y,
        rect.kwargs["rounding"],
        circle.args[1],
        circle.kwargs["thickness"],
        draws.add_text.call_args.args[0].x,
    )
    assert measured == pytest.approx(
        (
            10 + 4 * factor,
            20 + 6 * factor,
            3 * factor,
            8 * factor,
            2 * factor,
            10 + 30 * factor,
        )
    )
