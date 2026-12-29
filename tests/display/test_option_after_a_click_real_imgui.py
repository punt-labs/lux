"""Option is Alt after a click on another frame, and after a pause."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self
from unittest.mock import Mock

import pytest
from imgui_bundle import imgui

from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.keys.option_key import OptionKey
from punt_lux.display.terminal.painter import Painter
from punt_lux.display.terminal.remote import RemoteSession
from punt_lux.display.terminal.remote_phase import RemotePhase
from punt_lux.display.terminal.remote_sessions import RemoteSessions
from punt_lux.wire.stream.frames import FrameKind
from tests.display.real_imgui_popups import RealImguiPopups
from tests.display.test_room_naming_real_imgui import open_field

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.wire.stream.frames import Frame


class _Mac:
    """A Mac with a U.S. layout, where Option+N holds a tilde for the next letter."""

    display: RealImguiPopups
    _sent: list[Frame]
    _accent: str

    def __new__(cls, display: RealImguiPopups, sent: list[Frame]) -> Self:
        self = super().__new__(cls)
        self.display = display
        self._sent = sent
        self._accent = ""
        return self

    def option_n(self) -> None:
        """Strike Option+N; it is an accent unless Lux takes Option for Alt."""
        is_alt = OptionKey.shared().is_alt_in_terminal
        self._accent = "" if is_alt else "\N{SMALL TILDE}"
        self._strike("n" if is_alt else "", imgui.Key.mod_alt, imgui.Key.n)

    def e(self) -> None:
        """Strike E, which types the held accent first."""
        self._strike(f"{self._accent}e", imgui.Key.e)

    def resume(self) -> None:
        """Strike Ctrl+Shift+Space, which ends a pause in the terminal's input."""
        self._strike("", imgui.Key.mod_ctrl, imgui.Key.mod_shift, imgui.Key.space)

    def _strike(self, text: str, *keys: imgui.Key) -> None:
        io = imgui.get_io()
        for key in keys:
            io.add_key_event(key, True)
        for char in text:
            io.add_input_character(ord(char))
        self.display.frames(4)
        for key in reversed(keys):
            io.add_key_event(key, False)
        self.display.frames(4)

    def received(self) -> bytes:
        """Return what the terminal's program was sent."""
        return b"".join(f.payload for f in self._sent if f.kind is FrameKind.DATA)


@pytest.fixture
def mac(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Mac]:
    monkeypatch.setattr(Painter, "paint", Mock())
    display = RealImguiPopups(monkeypatch)
    sent: list[Frame] = []
    session = RemoteSession("shell", sent.append, host="okinos")
    session._phase = RemotePhase.READY  # as after the daemon's snapshot
    monkeypatch.setattr(RemoteSessions, "get", Mock(return_value=session))
    display.show_wire("term", {"kind": "terminal", "id": "t1", "session": "shell"})
    display.show_text("chart")
    display.show_input("form")
    display.frames(6)
    display.click_in("term", dx=60, dy=60)
    OptionKey.shared().strike("com.apple.keylayout.US")
    sent.clear()
    yield _Mac(display, sent)
    OptionKey.shared().strike("")
    KeyClaims.shared().begin_frame()
    session.close()
    display.destroy()


def test_option_n_then_e_leaves_no_accent_in_a_focused_terminal(mac: _Mac) -> None:
    mac.option_n()
    mac.e()
    assert mac.received() == b"\x1bne"


@pytest.mark.parametrize("arrangement", ["tiled", "untiled"])
def test_option_n_then_e_leaves_no_accent_after_a_click_on_a_chart(
    mac: _Mac, arrangement: str
) -> None:
    if arrangement == "untiled":
        mac.display.untile()
        mac.display.layout.raised(mac.display.key("chart"))  # from under the terminal
        mac.display.frames(3)
    for _ in range(2):  # a tile's first click hands the focus back by itself
        mac.display.click_in("chart", dx=60, dy=60)
    assert mac.display.focused_window_name().endswith("\x1fchart")
    assert mac.display.layout.input_owner == mac.display.key("term")
    mac.option_n()
    mac.e()
    assert mac.received() == b"\x1bne"


def test_a_clicked_frame_with_a_field_keeps_option_for_accents(mac: _Mac) -> None:
    mac.display.click_in("form", dx=60, dy=90)
    is_editing = imgui.get_io().want_text_input
    mac.option_n()
    mac.e()
    owner = mac.display.layout.input_owner
    assert (is_editing, owner) == (False, mac.display.key("form"))
    assert mac.received() == b""


def test_naming_a_room_keeps_option_for_accents(mac: _Mac) -> None:
    open_field(mac.display)
    assert not OptionKey.shared().is_alt_in_terminal


@pytest.mark.parametrize("clicks_on_chart", [0, 2])
def test_a_paused_terminal_holds_no_accent_for_when_it_resumes(
    mac: _Mac, clicks_on_chart: int
) -> None:
    for _ in range(clicks_on_chart):
        mac.display.click_in("chart", dx=60, dy=60)
    pause = RemoteSessions.get("shell")._input._pause
    pause.lose()
    mac.display.frames(3)
    mac.option_n()
    mac.e()
    assert (mac.received(), pause.is_held) == (b"", True)
    mac.resume()
    assert (mac.received(), pause.is_held) == (b"", False)
    mac.option_n()
    mac.e()
    assert mac.received() == b"\x1bne"
