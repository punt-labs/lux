"""Option keeps typing characters in a text field, from its first key."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Final, Self

import pytest
from imgui_bundle import ImVec2, imgui

from punt_lux.display.keys.option_key import OptionKey
from punt_lux.display.terminal.view import TerminalView

_FIELD: Final = ImVec2(620.0, 30.0)


class _Desk:
    """A focused terminal painted before a window that holds a text field."""

    typed: str
    _terminal: TerminalView

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._terminal = TerminalView(20, 4)
        self.typed = ""
        return self

    def close(self) -> None:
        self._terminal.close()

    def frame(self, *, focus_terminal: bool = False, focus_field: bool = False) -> None:
        imgui.get_io().delta_time = 1 / 60
        imgui.new_frame()
        imgui.set_next_window_pos(ImVec2(0, 0))
        imgui.set_next_window_size(ImVec2(500, 400))
        if focus_terminal:
            imgui.set_next_window_focus()
        imgui.begin("terminal", None, imgui.WindowFlags_.no_title_bar)
        self._terminal.render()
        imgui.end()
        imgui.set_next_window_pos(ImVec2(600, 0))
        imgui.set_next_window_size(ImVec2(200, 100))
        imgui.begin("field", None, imgui.WindowFlags_.no_title_bar)
        imgui.set_cursor_pos(ImVec2(10, 20))
        if focus_field:
            imgui.set_window_focus()
            imgui.set_keyboard_focus_here()
        _, self.typed = imgui.input_text("##name", self.typed)
        imgui.end()
        imgui.end_frame()


@pytest.fixture
def desk() -> Iterator[_Desk]:
    created = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = ImVec2(800.0, 600.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    OptionKey.shared().strike("com.apple.keylayout.US")
    desk = _Desk()
    desk.frame()
    desk.frame(focus_terminal=True)
    desk.frame()
    yield desk
    desk.close()
    OptionKey.shared().strike("")
    imgui.destroy_context(created)


def test_a_focused_terminal_takes_option_as_alt(desk: _Desk) -> None:
    desk.frame()
    assert OptionKey.shared().is_alt_in_terminal


def test_the_first_key_after_a_click_in_a_field_types_a_character(desk: _Desk) -> None:
    io = imgui.get_io()
    io.add_mouse_pos_event(_FIELD.x, _FIELD.y)
    desk.frame()
    io.add_mouse_button_event(0, True)
    desk.frame()
    assert not OptionKey.shared().is_alt_in_terminal
    io.add_mouse_button_event(0, False)
    desk.frame()
    io.add_input_character(ord("∫"))
    desk.frame()
    assert desk.typed == "∫"


def test_the_first_key_after_code_moves_focus_types_a_character(desk: _Desk) -> None:
    desk.frame(focus_field=True)
    desk.frame()  # ImGui opens a field for typing one frame after it is focused
    assert not OptionKey.shared().is_alt_in_terminal
    io = imgui.get_io()
    io.add_key_event(imgui.Key.mod_alt, True)
    io.add_key_event(imgui.Key.b, True)
    io.add_input_character(ord("∫"))
    for _ in range(3):  # ImGui takes a key and its character in separate frames
        desk.frame()
    assert desk.typed == "∫"
