"""The Display offers no target on a taken region and paints marks in place."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from imgui_bundle import imgui

from punt_lux.display.renderers.draw_element_renderer import DrawElementRenderer
from punt_lux.wire.model.elements.draw import DrawElement
from punt_lux.wire.model.elements.draw_marks import DrawPick
from punt_lux.wire.model.interaction import ValueChanged

_REGIONS: list[dict[str, object]] = [
    {"id": "left", "min": [10, 10], "max": [90, 90]},
    {"id": "right", "min": [110, 10], "max": [190, 90]},
]


@pytest.fixture
def context() -> Iterator[None]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(800, 600)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    try:
        yield
    finally:
        imgui.destroy_context()


def _board(**fields: object) -> DrawElement:
    mark = [{"cmd": "rect", "min": [20, 20], "max": [60, 60], "filled": True}]
    return DrawElement.from_dict(
        {
            "id": "board",
            "width": 200,
            "height": 100,
            "regions": _REGIONS,
            "marks": {"x": mark},
            "pick_mark": "x",
            **fields,
        }
    )


def _paint(canvas: DrawElement) -> tuple[float, float, int]:
    """Paint one frame; return the canvas corner and the vertices drawn."""
    imgui.new_frame()
    imgui.set_next_window_pos(imgui.ImVec2(0, 0))
    imgui.set_next_window_size(imgui.ImVec2(300, 250))
    imgui.begin("game")
    corner = imgui.get_cursor_screen_pos()
    draws = imgui.get_window_draw_list()
    before = draws.vtx_buffer.size()
    DrawElementRenderer().render(canvas)
    painted = draws.vtx_buffer.size() - before
    imgui.end()
    imgui.end_frame()
    return corner.x, corner.y, painted


def _selected_by_clicking(canvas: DrawElement) -> list[object]:
    """Click the middle of each region and return what each click selected."""
    chosen: list[object] = []
    canvas.add_handler(ValueChanged, lambda event: chosen.append(event.value))
    _paint(canvas)
    x, y, _ = _paint(canvas)
    io = imgui.get_io()
    for across in (50, 150):
        io.add_mouse_pos_event(x + across, y + 50)
        _paint(canvas)
        for down in (True, False):
            io.add_mouse_button_event(0, down)
            _paint(canvas)
    return chosen


def _replica(board: DrawElement) -> DrawElement:
    """Return the Display's copy, which records no pick of its own."""
    copy = DrawElement.from_dict(board.to_dict())
    copy.stand_in_for_hub_handlers({})
    return copy


def test_a_marked_region_offers_no_target(context: None) -> None:
    board = _replica(_board(marked={"left": "x"}))
    assert _selected_by_clicking(board) == [board.selection_value("right")]


def test_a_picked_drawing_offers_no_target(context: None) -> None:
    board = _board()
    board.stamp_show(1)
    board.apply_patch({"picked": DrawPick("left")})
    assert _selected_by_clicking(_replica(board)) == []


def test_a_mark_is_painted_from_its_regions_corner(
    context: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    corners: list[tuple[float, float]] = []
    board = _board(marked={"right": "x"})
    renderer = DrawElementRenderer
    original = renderer._draw_rect

    def spy(self: DrawElementRenderer, dl: object, cmd: object, view: object) -> None:
        low = view.point(cmd.min)  # type: ignore[attr-defined]
        corners.append((low.x, low.y))
        original(self, dl, cmd, view)  # type: ignore[arg-type]

    monkeypatch.setattr(renderer, "_draw_rect", spy)
    x, y, _ = _paint(board)
    assert corners == [(x + 110 + 20, y + 10 + 20)]


def test_only_a_marked_region_adds_to_the_picture(context: None) -> None:
    _paint(_board())
    plain = _paint(_board())[2]
    assert _paint(_board(marked={"left": "x"}))[2] > plain
