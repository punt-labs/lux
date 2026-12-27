"""Keys already typed go at once when a terminal stops reading the keyboard."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Literal, Self, final
from unittest.mock import Mock

import pytest
from imgui_bundle import ImVec2, imgui

from punt_lux.display.keys.chord import Chord
from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.terminal.painter import Painter
from punt_lux.display.terminal.view import TerminalView

type _Leave = Literal["focus", "claim", "page", "paste", "click", "collapse"]


@final
class _Desk:
    """A focused terminal in a real window, beside a window that can take focus."""

    _view: TerminalView
    _sent: list[bytes]

    def __new__(cls, view: TerminalView) -> Self:
        self = super().__new__(cls)
        self._view = view
        self._sent = []
        view.on_input = self._sent.append
        return self

    @property
    def sent(self) -> bytes:
        return b"".join(self._sent)

    def frame(self, leave: _Leave | None = None) -> None:
        io = imgui.get_io()
        io.delta_time = 1 / 60
        KeyClaims.shared().begin_frame()
        if leave == "claim":
            KeyClaims.shared().claim(Chord.lux("Left"))
        imgui.new_frame()
        imgui.set_next_window_pos(ImVec2(0, 0))
        imgui.set_next_window_size(ImVec2(500, 600))
        if leave == "collapse":
            imgui.set_next_window_collapsed(True)
        imgui.begin("terminal window")
        self._view.render_in_child("terminal", ImVec2(0, 220))
        imgui.end()
        imgui.set_next_window_pos(ImVec2(520, 0))
        if leave == "focus":
            imgui.set_next_window_focus()
        imgui.begin("other window")
        imgui.end()
        imgui.render()

    def focus(self) -> None:
        io = imgui.get_io()
        io.add_mouse_pos_event(60, 60)
        io.add_mouse_button_event(0, True)
        self.frame()
        self.frame()
        io.add_mouse_button_event(0, False)
        self.frame()
        self._sent.clear()

    def tap(self, key: imgui.Key, chars: str = "") -> None:
        io = imgui.get_io()
        io.add_key_event(key, True)
        for char in chars:
            io.add_input_character(ord(char))
        self.frame()
        io.add_key_event(key, False)
        self.frame()

    def leave(self, how: _Leave) -> None:
        """Spend one frame in which the terminal reads no keys."""
        io = imgui.get_io()
        if how in ("page", "paste"):
            io.add_key_event(imgui.Key.mod_shift, True)
            if how == "paste":
                imgui.set_clipboard_text("PASTED")
                io.add_key_event(imgui.Key.mod_ctrl, True)
            self.frame()
            key = imgui.Key.page_up if how == "page" else imgui.Key.v
            io.add_key_event(key, True)
        if how == "click":
            io.add_mouse_pos_event(700, 500)
            io.add_mouse_button_event(0, True)
        self.frame(how)
        if how == "focus":  # focus moves at the start of the frame after
            self.frame()


@pytest.fixture
def desk(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Desk]:
    context = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.config_mac_osx_behaviors = False
    io.display_size = ImVec2(800, 700)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    monkeypatch.setattr(Painter, "paint", Mock())
    view = TerminalView()
    desk = _Desk(view)
    desk.frame()
    desk.frame()
    desk.focus()
    yield desk
    KeyClaims.shared().begin_frame()
    view.close()
    imgui.destroy_context(context)


_LEAVES: tuple[_Leave, ...] = ("focus", "claim", "page", "paste", "click", "collapse")


@pytest.mark.parametrize("how", _LEAVES)
def test_committed_text_and_enter_go_before_keys_are_left(
    desk: _Desk, how: _Leave
) -> None:
    for key in (imgui.Key.n, imgui.Key.i, imgui.Key.h, imgui.Key.a, imgui.Key.o):
        desk.tap(key)
    desk.tap(imgui.Key.space, "你好")
    desk.tap(imgui.Key.enter)
    desk.leave(how)
    pasted = b"PASTED" if how == "paste" else b""
    assert desk.sent == "你好\r".encode() + pasted
