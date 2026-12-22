"""ImGuiChords: the one reader of ImGui key state, against a real context."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from imgui_bundle import ImVec2, imgui

from punt_lux.display.keys.chord import Chord, Modifier
from punt_lux.display.keys.imgui_chords import ImGuiChords


def _frame() -> None:
    imgui.get_io().delta_time = 1 / 60
    imgui.new_frame()
    imgui.render()


@pytest.fixture
def io() -> Iterator[imgui.IO]:
    imgui.create_context()
    context_io = imgui.get_io()
    context_io.set_ini_filename(None)
    context_io.display_size = ImVec2(800, 700)
    context_io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    context_io.config_mac_osx_behaviors = False
    _frame()
    try:
        yield context_io
    finally:
        imgui.destroy_context()


def _hold(io: imgui.IO, *keys: imgui.Key) -> None:
    for key in keys:
        io.add_key_event(key, True)
    _frame()


def test_ctrl_and_shift_together_are_the_lux_modifier(io: imgui.IO) -> None:
    _hold(io, imgui.Key.mod_ctrl, imgui.Key.mod_shift)
    assert ImGuiChords().modifiers() == {Modifier.LUX}


def test_ctrl_alone_is_not_lux(io: imgui.IO) -> None:
    _hold(io, imgui.Key.mod_ctrl)
    chords = ImGuiChords()
    assert not chords.lux_held()
    assert chords.modifiers() == {Modifier.CTRL}


def test_lux_with_alt_is_not_plain_lux(io: imgui.IO) -> None:
    _hold(io, imgui.Key.mod_ctrl, imgui.Key.mod_shift, imgui.Key.mod_alt)
    assert ImGuiChords().modifiers() == {Modifier.LUX, Modifier.ALT}


def test_cmd_is_the_lux_modifier_on_mac(io: imgui.IO) -> None:
    io.config_mac_osx_behaviors = True
    _hold(io, imgui.Key.mod_super)  # ImGui swaps Cmd and Ctrl on macOS
    assert ImGuiChords().modifiers() == {Modifier.LUX}


def test_pressed_names_the_key_with_its_modifiers(io: imgui.IO) -> None:
    _hold(io, imgui.Key.mod_ctrl, imgui.Key.mod_shift)
    io.add_key_event(imgui.Key.left_arrow, True)
    imgui.new_frame()
    pressed = ImGuiChords().pressed({"Left", "W"})
    imgui.render()
    assert pressed == (Chord.lux("Left"),)


def test_a_key_nobody_bound_is_not_read(io: imgui.IO) -> None:
    io.add_key_event(imgui.Key.left_arrow, True)
    imgui.new_frame()
    pressed = ImGuiChords().pressed({"W"})
    imgui.render()
    assert pressed == ()


def test_unknown_key_name_is_never_pressed(io: imgui.IO) -> None:
    imgui.new_frame()
    pressed = ImGuiChords().pressed({"NoSuchKey"})
    imgui.render()
    assert pressed == ()


def test_a_held_key_is_one_press(io: imgui.IO) -> None:
    chords = ImGuiChords()
    _hold(io, imgui.Key.mod_ctrl, imgui.Key.mod_shift)
    io.add_key_event(imgui.Key.w, True)
    seen = 0
    for _ in range(4):
        io.delta_time = 1.0  # long enough that a held key would auto-repeat
        imgui.new_frame()
        seen += len(chords.pressed({"W"}))
        imgui.render()
    assert seen == 1


def test_no_chord_is_read_while_a_text_field_is_edited(io: imgui.IO) -> None:
    _hold(io, imgui.Key.mod_ctrl, imgui.Key.mod_shift)
    io.add_key_event(imgui.Key.left_arrow, True)
    imgui.new_frame()
    io.want_text_input = True
    pressed = ImGuiChords().pressed({"Left"})
    imgui.render()
    assert pressed == ()


def test_chords_are_read_when_no_text_field_is_edited(io: imgui.IO) -> None:
    _hold(io, imgui.Key.mod_ctrl, imgui.Key.mod_shift)
    io.add_key_event(imgui.Key.left_arrow, True)
    imgui.new_frame()
    io.want_text_input = False
    pressed = ImGuiChords().pressed({"Left"})
    imgui.render()
    assert pressed == (Chord.lux("Left"),)
