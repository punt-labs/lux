"""Chords are read with the modifiers they were struck with, however quick."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from punt_lux.display.keys.chord import Chord
from punt_lux.display.keys.imgui_chords import ImGuiChords
from tests.display.glfw_keyboard import GlfwKeyboard

if TYPE_CHECKING:
    from collections.abc import Iterator

_NAMES = ("Left", "Return", "Right")


@pytest.fixture
def keyboard() -> Iterator[GlfwKeyboard]:
    context = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(800, 600)
    io.config_mac_osx_behaviors = False
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    yield GlfwKeyboard()
    imgui.destroy_context(context)


def _chords(frames: int = 8) -> list[Chord]:
    read: list[Chord] = []
    for _ in range(frames):
        imgui.get_io().delta_time = 1 / 60
        imgui.new_frame()
        read += ImGuiChords().pressed(_NAMES)
        imgui.render()
    return read


@pytest.mark.parametrize("name", _NAMES)
def test_a_chord_let_go_within_a_frame_is_still_the_chord(
    keyboard: GlfwKeyboard, name: str
) -> None:
    key = {"Left": "left", "Return": "enter", "Right": "right"}[name]

    keyboard.send("+ctrl +shift")
    assert _chords(frames=1) == []
    keyboard.send(f"+{key} -ctrl -shift -{key}")

    assert _chords() == [Chord.lux(name)]


def test_a_bare_key_struck_before_the_modifiers_is_not_a_chord(
    keyboard: GlfwKeyboard,
) -> None:
    keyboard.send("+enter +ctrl +shift -enter -ctrl -shift")

    assert _chords() == [Chord("Return")]


def test_a_chord_then_a_bare_key_are_each_read_as_struck(
    keyboard: GlfwKeyboard,
) -> None:
    keyboard.send("+ctrl +shift")
    assert _chords(frames=1) == []
    keyboard.send("+enter -ctrl -shift -enter +enter -enter")

    assert _chords() == [Chord.lux("Return"), Chord("Return")]
