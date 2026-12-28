"""The same visible and clickable rectangle survives label changes."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from imgui_bundle import imgui

from punt_lux.display.renderers.button_renderer import ButtonRenderer
from punt_lux.wire.model.elements.button import ButtonElement
from punt_lux.wire.model.interaction import ButtonClicked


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


def _paint(button: ButtonElement) -> tuple[float, float, float, float]:
    imgui.new_frame()
    imgui.set_next_window_size(imgui.ImVec2(320, 180))
    imgui.begin("game")
    ButtonRenderer().render(button)
    pos = imgui.get_item_rect_min()
    size = imgui.get_item_rect_size()
    imgui.end()
    imgui.end_frame()
    return pos.x, pos.y, size.x, size.y


def test_new_game_can_be_clicked_beyond_the_label(context: None) -> None:
    button = ButtonElement.from_dict(
        {"id": "restart", "label": "New game", "width": 160, "height": 40}
    )
    clicks: list[ButtonClicked] = []
    button.add_handler(ButtonClicked, clicks.append)
    _paint(button)
    x, y, width, height = _paint(button)
    assert (width, height) == (160, 40)
    io = imgui.get_io()
    io.add_mouse_pos_event(x + width - 5, y + height - 5)
    _paint(button)
    for down in (True, False):
        io.add_mouse_button_event(0, down)
        _paint(button)
    assert len(clicks) == 1
    button.apply_patch({"label": "X", "disabled": True})
    assert _paint(button) == (x, y, width, height)
    for down in (True, False):
        io.add_mouse_button_event(0, down)
        _paint(button)
    assert len(clicks) == 1
