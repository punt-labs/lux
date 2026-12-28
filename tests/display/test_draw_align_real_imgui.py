"""A centred drawing sits in the middle of the room it has, targets and all."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING, Literal

import pytest
from imgui_bundle import imgui

from punt_lux.wire.model.elements.draw import DrawElement
from punt_lux.wire.model.interaction import ValueChanged

if TYPE_CHECKING:
    from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory

_WIDTH, _HEIGHT = 120, 40


@pytest.fixture
def context() -> Iterator[None]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(1200, 700)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    try:
        yield
    finally:
        imgui.destroy_context()


@pytest.fixture
def player(real_imgui_factory: ImGuiRendererFactory) -> Callable[..., DrawElement]:
    """Return a maker of drawings that paint through the real leaf path."""

    def make(align: Literal["left", "center"] = "center") -> DrawElement:
        canvas = _player(align)
        canvas.bind_renderer_factory(real_imgui_factory)
        return canvas

    return make


def _player(align: Literal["left", "center"]) -> DrawElement:
    return DrawElement.from_dict(
        {
            "tooltip": "Transport",
            "id": "controls",
            "width": _WIDTH,
            "height": _HEIGHT,
            "align": align,
            "handlers": [{"event": "click", "factory": "noop"}],
            "regions": [{"id": "play", "min": [40, 0], "max": [80, 40]}],
        }
    )


def _paint(canvas: DrawElement, window_width: float) -> tuple[float, float, float]:
    """Return the drawing's left edge, the room it had, and the next element's left."""
    imgui.new_frame()
    imgui.set_next_window_size(imgui.ImVec2(window_width, 250))
    imgui.begin("player")
    start = imgui.get_cursor_screen_pos().x
    room = imgui.get_content_region_avail().x
    canvas.render()
    left = imgui.get_item_rect_min().x - start
    imgui.text("next")
    after = imgui.get_item_rect_min().x - start
    imgui.end()
    imgui.end_frame()
    return left, room, after


@pytest.mark.parametrize("window_width", [300.0, 701.0])
def test_a_centred_drawing_moves_by_half_the_spare_width(
    context: None, player: Callable[..., DrawElement], window_width: float
) -> None:
    canvas = player()
    _paint(canvas, window_width)
    left, room, after = _paint(canvas, window_width)
    assert left == (room - _WIDTH) // 2
    assert after == 0


def test_a_left_drawing_stays_at_the_left(
    context: None, player: Callable[..., DrawElement]
) -> None:
    canvas = player("left")
    _paint(canvas, 300)
    assert _paint(canvas, 300)[0] == 0


def test_a_drawing_wider_than_its_room_stays_at_the_left(
    context: None, player: Callable[..., DrawElement]
) -> None:
    canvas = player()
    _paint(canvas, 80)
    assert _paint(canvas, 80)[0] == 0


def test_beside_something_it_is_centred_in_what_is_left_of_the_line(
    context: None, player: Callable[..., DrawElement]
) -> None:
    canvas = player()

    def paint() -> tuple[float, float, float]:
        imgui.new_frame()
        imgui.set_next_window_size(imgui.ImVec2(500, 250))
        imgui.begin("player")
        imgui.text("Volume")
        line = imgui.get_item_rect_min()
        imgui.same_line()
        start = imgui.get_cursor_screen_pos().x
        room = imgui.get_content_region_avail().x
        canvas.render()
        corner = imgui.get_item_rect_min()
        imgui.end()
        imgui.end_frame()
        return corner.x - start, corner.y - line.y, (room - _WIDTH) // 2

    paint()
    moved, dropped, half = paint()
    assert (moved, dropped) == (half, 0)


def test_a_click_on_a_centred_region_reports_it(
    context: None, player: Callable[..., DrawElement]
) -> None:
    canvas = player()
    events: list[object] = []
    canvas.add_handler(ValueChanged, lambda event: events.append(event.value))
    imgui.get_io().add_mouse_pos_event(-1, -1)

    def paint() -> tuple[float, float]:
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(imgui.ImVec2(500, 250))
        imgui.begin("player")
        canvas.render()
        corner = imgui.get_item_rect_min()
        imgui.end()
        imgui.end_frame()
        return corner.x, corner.y

    paint()
    x, y = paint()
    io = imgui.get_io()
    io.add_mouse_pos_event(x + 60, y + 20)
    paint()
    io.add_mouse_button_event(0, True)
    paint()
    io.add_mouse_button_event(0, False)
    paint()
    assert events == ["play"]


@pytest.mark.parametrize("neighbour", [0, 400])
def test_a_frame_fitted_to_its_content_settles_as_if_left_aligned(
    context: None, player: Callable[..., DrawElement], neighbour: int
) -> None:
    def widths(align: Literal["left", "center"]) -> list[float]:
        canvas = player(align)
        seen: list[float] = []
        for _ in range(40):
            imgui.new_frame()
            imgui.begin(
                f"{align}-{neighbour}",
                flags=imgui.WindowFlags_.always_auto_resize.value,
            )
            canvas.render()
            if neighbour:
                imgui.dummy(imgui.ImVec2(neighbour, 10))
            seen.append(imgui.get_window_width())
            imgui.end()
            imgui.end_frame()
        return seen

    assert widths("center")[3:] == widths("left")[3:]


def test_a_centred_drawing_records_the_rect_of_its_canvas(
    context: None,
    player: Callable[..., DrawElement],
    real_imgui_factory: ImGuiRendererFactory,
) -> None:
    canvas = player()
    geometry = real_imgui_factory.geometry
    geometry.enter_scene("s")

    def paint() -> tuple[float, float, float]:
        imgui.new_frame()
        imgui.set_next_window_size(imgui.ImVec2(701, 250))
        imgui.begin("player")
        start = imgui.get_cursor_screen_pos()
        room = imgui.get_content_region_avail().x
        canvas.render()
        imgui.end()
        imgui.end_frame()
        geometry.complete()
        return start.x + (room - _WIDTH) // 2, start.y, _WIDTH

    paint()
    left, top, width = paint()
    painted = geometry.recorder.snapshot().element_for("s", "controls")
    assert painted is not None
    rect = painted.rect
    assert (rect.x, rect.y, rect.width, rect.height) == (left, top, width, _HEIGHT)


@pytest.mark.parametrize(("over_the_drawing", "shown"), [(True, True), (False, False)])
def test_a_centred_drawing_shows_its_tooltip_only_over_itself(
    context: None,
    player: Callable[..., DrawElement],
    over_the_drawing: bool,
    shown: bool,
) -> None:
    canvas = player()
    io = imgui.get_io()
    io.delta_time = 0.5

    def paint() -> tuple[float, float, float]:
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(imgui.ImVec2(701, 250))
        imgui.begin("player")
        start = imgui.get_cursor_screen_pos()
        room = imgui.get_content_region_avail().x
        canvas.render()
        imgui.end()
        imgui.end_frame()
        return start.x, start.y, (room - _WIDTH) // 2

    paint()
    left, top, gap = paint()
    across = gap + _WIDTH / 2 if over_the_drawing else gap / 2
    io.add_mouse_pos_event(left + across, top + _HEIGHT / 2)
    for _ in range(6):
        paint()
    tooltip = imgui.internal.find_window_by_name("##Tooltip_00")
    assert (tooltip is not None and tooltip.was_active) is shown
