"""Which keys count as lost when a pane on screen cannot take input."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Self, final
from unittest.mock import Mock

import pytest
from imgui_bundle import imgui

from punt_lux.display.keys.chord import Platform
from punt_lux.display.keys.imgui_chords import ImGuiChords
from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.keys.key_dispatch import KeyDispatch
from punt_lux.display.keys.key_layout import KeyLayout
from punt_lux.display.keys.key_map import MenuShortcut
from punt_lux.display.keys.terminal_quiet import TerminalQuiet
from punt_lux.display.terminal.lost_keys import LostKeys


@final
class _Desk:
    """A pane that cannot take input behind the Display's real key handling."""

    losses: int
    fired: list[str]
    has_focus: bool  # the terminal panel has the keyboard
    is_open = is_awaiting_release = is_naming = False
    _dispatch: KeyDispatch
    _quiet: TerminalQuiet
    _lost: LostKeys

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.losses, self.fired, self.has_focus = 0, [], False
        self._dispatch = KeyDispatch(
            base=KeyLayout.defaults(Platform.OTHER).keymap(),
            chords=ImGuiChords(),
            claims=KeyClaims.shared(),
            tiles=Mock(),
            commands=Mock(),
            menu=self,
            naming=self,
        )
        self._quiet = TerminalQuiet(self, self)
        self._lost = LostKeys(self._lose)
        return self

    def _lose(self) -> None:
        self.losses += 1

    def shortcuts(self) -> Sequence[MenuShortcut]:
        return (MenuShortcut("new-terminal", "Mod+Return"),)

    def fire(self, item_key: str) -> None:
        self.fired.append(item_key)

    def cancel_name(self) -> None:
        """No name field to close."""

    def frame(self, frames: int = 1) -> None:
        for _ in range(frames):
            imgui.get_io().delta_time = 1 / 20
            imgui.new_frame()
            self._dispatch.run()
            self._quiet.run()
            self._lost.unavailable()
            imgui.render()

    def keys(self, *keys: imgui.Key, down: bool, frames: int = 1) -> None:
        for key in keys:
            imgui.get_io().add_key_event(key, down)
        self.frame(frames)


@pytest.fixture
def desk() -> Iterator[_Desk]:
    context = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename("")
    io.config_mac_osx_behaviors = False
    io.display_size = imgui.ImVec2(800, 600)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    desk = _Desk()
    desk.frame(2)
    try:
        yield desk
    finally:
        KeyClaims.shared().begin_frame()
        imgui.destroy_context(context)


_NEW = (imgui.Key.mod_ctrl, imgui.Key.mod_shift)
_PICK = (*_NEW, imgui.Key.mod_alt)


@pytest.mark.parametrize("held", [_NEW, _PICK], ids=["new", "pick"])
@pytest.mark.parametrize("modifiers_first", [True, False], ids=["mods-up", "enter-up"])
def test_opening_a_terminal_by_chord_loses_nothing(
    desk: _Desk, held: tuple[imgui.Key, ...], modifiers_first: bool
) -> None:
    desk.keys(*held, down=True)
    desk.keys(imgui.Key.enter, down=True, frames=30)  # held long enough to repeat
    order = [held, (imgui.Key.enter,)]
    for keys in order if modifiers_first else reversed(order):
        desk.keys(*keys, down=False, frames=10)

    assert desk.losses == 0


@pytest.mark.parametrize("key", [imgui.Key.enter, imgui.Key.a])
def test_a_key_held_with_no_chord_is_lost_for_as_long_as_it_is_down(
    desk: _Desk, key: imgui.Key
) -> None:
    desk.keys(key, down=True, frames=30)

    assert desk.losses >= 29


def test_enter_pressed_again_after_the_chord_is_lost(desk: _Desk) -> None:
    desk.keys(*_NEW, down=True)
    desk.keys(imgui.Key.enter, down=True, frames=3)
    desk.keys(*_NEW, imgui.Key.enter, down=False, frames=3)

    desk.keys(imgui.Key.enter, down=True)
    desk.keys(imgui.Key.enter, down=False, frames=2)

    assert desk.losses >= 1


def test_typing_over_a_still_held_chord_key_is_lost(desk: _Desk) -> None:
    desk.keys(*_NEW, down=True)
    desk.keys(imgui.Key.enter, down=True, frames=3)
    desk.keys(*_NEW, down=False, frames=3)

    imgui.get_io().add_input_character(ord("l"))
    desk.keys(imgui.Key.l, down=True, frames=3)

    assert desk.losses >= 1


def test_a_held_chord_key_types_no_lost_character(desk: _Desk) -> None:
    desk.keys(*_NEW, down=True)
    desk.keys(imgui.Key.enter, down=True, frames=3)

    imgui.get_io().add_input_character(ord("\r"))
    desk.frame(3)

    assert desk.losses == 0


def test_the_focused_terminal_panel_keeps_its_keys(desk: _Desk) -> None:
    desk.has_focus = True

    for key in (imgui.Key.down_arrow, imgui.Key.tab, imgui.Key.enter):
        desk.keys(key, down=True, frames=3)
        desk.keys(key, down=False, frames=3)

    assert desk.losses == 0


def test_keys_are_lost_again_once_the_panel_lets_go(desk: _Desk) -> None:
    desk.has_focus = True
    desk.frame(2)
    desk.has_focus = False

    desk.keys(imgui.Key.enter, down=True, frames=3)

    assert desk.losses >= 1
