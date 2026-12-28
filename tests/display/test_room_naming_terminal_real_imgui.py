"""A terminal in a frame hears nothing typed into the name field, then hears again."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest
from imgui_bundle import imgui

from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.terminal.painter import Painter
from punt_lux.display.terminal.remote import RemoteSession
from punt_lux.display.terminal.remote_phase import RemotePhase
from punt_lux.display.terminal.remote_sessions import RemoteSessions
from punt_lux.wire.stream.frames import FrameKind
from tests.display.real_imgui_popups import RealImguiPopups
from tests.display.test_room_naming_real_imgui import (
    open_field,
    press,
    room_name,
    type_text,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.wire.stream.frames import Frame


class _Terminal:
    """A frame holding a live terminal, and every byte its session was sent."""

    def __init__(self, display: RealImguiPopups, sent: list[Frame]) -> None:
        self.display = display
        self._sent = sent

    def typed(self) -> bytes:
        """Return and forget what the terminal has received."""
        data = b"".join(f.payload for f in self._sent if f.kind is FrameKind.DATA)
        self._sent.clear()
        return data


@pytest.fixture
def terminal(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Terminal]:
    monkeypatch.setattr(Painter, "paint", Mock())
    display = RealImguiPopups(monkeypatch)
    sent: list[Frame] = []
    session = RemoteSession("shell", sent.append, host="okinos")
    session._phase = RemotePhase.READY  # as after the daemon's snapshot

    def held(_name: str) -> RemoteSession:
        return session

    monkeypatch.setattr(RemoteSessions, "get", held)
    display.show_wire("term", {"kind": "terminal", "id": "t1", "session": "shell"})
    display.frames(6)
    display.click_in("term", dx=60, dy=60)
    rig = _Terminal(display, sent)
    rig.typed()
    yield rig
    KeyClaims.shared().begin_frame()
    session.close()
    display.destroy()


def test_the_terminal_panels_chord_does_not_reach_the_terminal(
    terminal: _Terminal,
) -> None:
    io = imgui.get_io()
    mods = [imgui.Key.mod_ctrl, imgui.Key.mod_alt]
    if not io.config_mac_osx_behaviors:
        mods.append(imgui.Key.mod_shift)
    for key in (*mods, imgui.Key.enter):
        io.add_key_event(key, True)
    terminal.display.frames(30)
    for key in (imgui.Key.enter, *reversed(mods)):
        io.add_key_event(key, False)
    terminal.display.frames(4)

    assert terminal.typed() == b""


def test_the_terminal_reads_what_is_typed_before_the_field_opens(
    terminal: _Terminal,
) -> None:
    type_text(terminal.display, "ls")

    assert terminal.typed() == b"ls"


@pytest.mark.parametrize("closing", [imgui.Key.enter, imgui.Key.escape])
def test_nothing_typed_in_the_field_or_closing_it_reaches_the_terminal(
    terminal: _Terminal, closing: imgui.Key
) -> None:
    open_field(terminal.display)
    type_text(terminal.display, "Deploys")
    press(terminal.display, imgui.Key.left_arrow)
    press(terminal.display, imgui.Key.backspace)

    press(terminal.display, closing)

    assert terminal.typed() == b""


@pytest.mark.parametrize(
    ("closing", "name"), [(imgui.Key.enter, "Deploys"), (imgui.Key.escape, "")]
)
def test_the_terminal_has_the_keyboard_again_after_the_field(
    terminal: _Terminal, closing: imgui.Key, name: str
) -> None:
    open_field(terminal.display)
    type_text(terminal.display, "Deploys")
    press(terminal.display, closing)

    type_text(terminal.display, "pwd")

    assert (terminal.typed(), room_name(terminal.display)) == (b"pwd", name)
