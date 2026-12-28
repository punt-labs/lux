"""Nothing of a Display chord reaches a terminal, however its keys come up."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Self, final
from unittest.mock import Mock

import pytest
from imgui_bundle import ImVec2, imgui

from punt_lux.display.keys.chord import Platform
from punt_lux.display.keys.imgui_chords import ImGuiChords
from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.keys.key_dispatch import KeyDispatch
from punt_lux.display.keys.key_layout import KeyLayout
from punt_lux.display.keys.key_map import MenuShortcut
from punt_lux.display.keys.terminal_quiet import TerminalQuiet
from punt_lux.display.terminal.painter import Painter
from punt_lux.display.terminal.view import TerminalView
from punt_lux.display.tiling.tile_action import LayoutAction, MoveToRoom, SwitchRoom


@final
class _Desk:
    """A focused terminal behind the Display's real dispatch and quieting."""

    view: TerminalView
    sent: list[bytes]
    applied: list[LayoutAction]
    _dispatch: KeyDispatch
    _quiet: TerminalQuiet
    is_open = is_awaiting_release = is_naming = has_focus = False

    def __new__(cls, view: TerminalView) -> Self:
        self = super().__new__(cls)
        self.view = view
        self.sent = []
        self.applied = []
        view.on_input = self.sent.append
        self._dispatch = KeyDispatch(
            base=KeyLayout.defaults(Platform.OTHER).keymap(),
            chords=ImGuiChords(),
            claims=KeyClaims.shared(),
            tiles=self,
            commands=Mock(),
            menu=self,
            naming=self,
        )
        self._quiet = TerminalQuiet(self, self)
        return self

    def apply(self, action: LayoutAction) -> None:
        self.applied.append(action)

    def cancel_name(self) -> None:
        """No name field to close."""

    def shortcuts(self) -> Sequence[MenuShortcut]:
        return ()

    def fire(self, item_key: str) -> None:
        """No menu item declares a key here."""

    def frame(self, frames: int = 1) -> None:
        for _ in range(frames):
            imgui.get_io().delta_time = 1 / 20
            imgui.new_frame()
            self._dispatch.run()
            self._quiet.run()
            imgui.set_next_window_pos(ImVec2(0, 0))
            imgui.set_next_window_size(ImVec2(500, 600))
            imgui.begin("terminal window")
            self.view.render_in_child("terminal", ImVec2(0, 220))
            imgui.end()
            imgui.render()

    def key(self, key: imgui.Key, *, down: bool) -> None:
        imgui.get_io().add_key_event(key, down)


@pytest.fixture
def desk(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Desk]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    # The desk binds Platform.OTHER's keys, so ImGui must read keys as it does
    # there: a macOS build otherwise swaps Ctrl and Cmd.
    io.config_mac_osx_behaviors = False
    io.display_size = ImVec2(800, 700)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    monkeypatch.setattr(Painter, "paint", Mock())
    view = TerminalView()
    desk = _Desk(view)
    desk.frame(2)
    io.add_mouse_pos_event(60, 60)
    io.add_mouse_button_event(0, True)
    desk.frame(2)
    io.add_mouse_button_event(0, False)
    desk.frame(2)
    desk.sent.clear()
    try:
        yield desk
    finally:
        KeyClaims.shared().begin_frame()
        view.close()
        imgui.destroy_context()


_ALT_SHIFT = (imgui.Key.mod_alt, imgui.Key.mod_shift)
_CTRL_SHIFT = (imgui.Key.mod_ctrl, imgui.Key.mod_shift)


@pytest.mark.parametrize("first_up", [imgui.Key.mod_alt, imgui.Key.mod_shift, None])
def test_alt_shift_digit_types_nothing(desk: _Desk, first_up: imgui.Key | None) -> None:
    for held in _ALT_SHIFT:
        desk.key(held, down=True)
    desk.frame()
    desk.key(imgui.Key._3, down=True)
    imgui.get_io().add_input_character(ord("#"))
    desk.frame()
    if first_up is not None:
        desk.key(first_up, down=False)
    for _ in range(20):  # the key repeats, and the system types for each
        imgui.get_io().add_input_character(ord("#"))
        desk.frame()
    desk.key(imgui.Key._3, down=False)
    desk.frame(3)

    assert (b"".join(desk.sent), desk.applied) == (b"", [MoveToRoom(3)])


def test_typing_after_the_chord_arrives(desk: _Desk) -> None:
    for held in _ALT_SHIFT:
        desk.key(held, down=True)
    desk.key(imgui.Key._3, down=True)
    desk.frame(3)
    for held in (*_ALT_SHIFT, imgui.Key._3):
        desk.key(held, down=False)
    desk.frame(3)
    imgui.get_io().add_input_character(ord("x"))
    desk.frame(2)

    assert b"".join(desk.sent) == b"x"


def test_ctrl_shift_digit_only_goes(desk: _Desk) -> None:
    for held in _CTRL_SHIFT:
        desk.key(held, down=True)
    desk.frame()
    desk.key(imgui.Key._3, down=True)
    desk.frame(20)

    assert (b"".join(desk.sent), desk.applied) == (b"", [SwitchRoom(3)])


def test_a_letter_typed_over_a_held_chord_key_arrives(desk: _Desk) -> None:
    for held in _ALT_SHIFT:
        desk.key(held, down=True)
    desk.key(imgui.Key._3, down=True)
    desk.frame(3)
    for held in _ALT_SHIFT:
        desk.key(held, down=False)
    desk.frame(2)

    desk.key(imgui.Key.l, down=True)
    imgui.get_io().add_input_character(ord("l"))
    desk.frame(2)

    assert b"".join(desk.sent) == b"l"


def test_a_late_character_over_a_held_chord_key_arrives(desk: _Desk) -> None:
    """An input method hands the character over frames after its key."""
    for held in _ALT_SHIFT:
        desk.key(held, down=True)
    desk.key(imgui.Key._3, down=True)
    desk.frame(3)
    for held in _ALT_SHIFT:
        desk.key(held, down=False)
    desk.frame(2)

    desk.key(imgui.Key.l, down=True)
    desk.frame(2)
    imgui.get_io().add_input_character(ord("l"))
    desk.frame(2)

    assert b"".join(desk.sent) == b"l"
