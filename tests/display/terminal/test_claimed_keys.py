"""A focused terminal gets every key the Display did not claim, and none it did."""

from __future__ import annotations

from collections.abc import Iterator
from unittest.mock import Mock

import pytest
from imgui_bundle import ImVec2, imgui

from punt_lux.display.keys.chord import Chord
from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.terminal.painter import Painter
from punt_lux.display.terminal.view import TerminalView


class _Rig:
    """One terminal in a real ImGui window, focused by a click."""

    def __init__(self, view: TerminalView) -> None:
        self.view = view
        self.sent: list[bytes] = []
        view.on_input = self.sent.append

    @staticmethod
    def frame(view: TerminalView) -> None:
        io = imgui.get_io()
        io.delta_time = 1 / 60
        imgui.new_frame()
        imgui.set_next_window_pos(ImVec2(0, 0))
        imgui.set_next_window_size(ImVec2(500, 600))
        imgui.begin("terminal window")
        view.render_in_child("terminal", ImVec2(0, 220))
        imgui.end()
        imgui.render()

    def step(self) -> None:
        self.frame(self.view)

    def typed(self) -> bytes:
        data = b"".join(self.sent)
        self.sent.clear()
        return data


@pytest.fixture
def rig(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Rig]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = ImVec2(800, 700)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    monkeypatch.setattr(Painter, "paint", Mock())
    view = TerminalView()
    rig = _Rig(view)
    rig.step()
    rig.step()
    io.add_mouse_pos_event(60, 60)
    io.add_mouse_button_event(0, True)
    rig.step()
    rig.step()
    io.add_mouse_button_event(0, False)
    rig.step()
    rig.typed()
    KeyClaims.shared().begin_frame()
    try:
        yield rig
    finally:
        KeyClaims.shared().begin_frame()
        view.close()
        imgui.destroy_context()


def test_an_unclaimed_key_reaches_the_terminal(rig: _Rig) -> None:
    imgui.get_io().add_input_character(ord("x"))
    rig.step()
    rig.step()
    assert rig.typed() == b"x"


def test_a_claimed_chord_is_not_encoded_to_the_terminal(rig: _Rig) -> None:
    io = imgui.get_io()
    KeyClaims.shared().claim(Chord.lux("Left"))
    io.add_key_event(imgui.Key.mod_ctrl, True)
    io.add_key_event(imgui.Key.mod_shift, True)
    rig.step()
    io.add_key_event(imgui.Key.left_arrow, True)
    rig.step()
    rig.step()
    assert rig.typed() == b""


def test_the_same_chord_unclaimed_is_encoded_to_the_terminal(rig: _Rig) -> None:
    io = imgui.get_io()
    io.add_key_event(imgui.Key.mod_ctrl, True)
    io.add_key_event(imgui.Key.mod_shift, True)
    rig.step()
    io.add_key_event(imgui.Key.left_arrow, True)
    rig.step()
    rig.step()
    assert rig.typed() != b""


def test_plain_ctrl_c_still_reaches_the_terminal(rig: _Rig) -> None:
    io = imgui.get_io()
    io.add_key_event(imgui.Key.mod_ctrl, True)
    rig.step()
    io.add_key_event(imgui.Key.c, True)
    rig.step()
    rig.step()
    assert rig.typed().startswith(b"\x03")
