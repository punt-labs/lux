"""A restarted Display pauses the terminals an earlier one showed, and no other."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest
from imgui_bundle import imgui

from punt_lux.display.handoff import Handoff
from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.terminal.input_pauses import InputPauses
from punt_lux.display.terminal.painter import Painter
from punt_lux.display.terminal.remote import RemoteSession
from punt_lux.display.terminal.remote_pools import RemotePools
from punt_lux.display.terminal.remote_sessions import RemoteSessions
from punt_lux.terminal.snapshot import encode_binary, snapshot_version, tracked_terminal
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.stream.frames import Frame, FrameKind
from tests.display.real_imgui_popups import OTHER_HUB, RealImguiPopups
from tests.display.test_room_naming_real_imgui import press, type_text

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

_HERE = HubId("hub.example.com", 4242)


class _Display:
    """One Display's terminals across restarts, and what each shell was sent."""

    def __init__(
        self, imgui_display: RealImguiPopups, record: Path, patch: pytest.MonkeyPatch
    ) -> None:
        self.imgui = imgui_display
        self._record, self._patch = record, patch
        self._sent: dict[str, list[Frame]] = {}
        self._sessions: dict[str, RemoteSession] = {}
        self.restart()

    def restart(self) -> None:
        """Replace everything a Display process holds; the record stays on disk."""
        self.close()
        self._sessions = {}
        self._pauses = InputPauses(self._record)
        self._pools = RemotePools(Handoff.detached(), self._pauses)
        self._patch.setattr(RemoteSessions, "_pools", self._pools)
        self._patch.setattr(RemoteSessions, "get", self.session)

    def session(self, name: str) -> RemoteSession:
        if name not in self._sessions:
            sent = self._sent.setdefault(name, [])
            self._sessions[name] = RemoteSession(
                name,
                sent.append,
                host=name,
                pauses=self._pauses,
            )
        return self._sessions[name]

    def show(self, name: str, hub: HubId = _HERE) -> None:
        spec = {"kind": "terminal", "id": f"t-{name}", "session": name}
        self.imgui.show_wire(name, spec, hub=hub, end_action="owner")
        self.imgui.frames(2)

    def attach(self, name: str) -> None:
        """Send ``name``'s screen, as the daemon does on every attach."""
        data = encode_binary(tracked_terminal(20, 4))
        session = self.session(name)
        session.begin(
            {
                "session": name,
                "position": 0,
                "cols": 20,
                "rows": 4,
                "snapshot_version": snapshot_version(),
                "format": "binary",
                "size": len(data),
                "channel": 1,
                "ended": False,
                "exit_code": None,
            }
        )
        session.receive(Frame(1, FrameKind.SNAPSHOT, data))
        self.imgui.frames(6)

    def click(self, name: str) -> None:
        self.imgui.click_in(name, dx=60, dy=60)

    def type(self) -> None:
        type_text(self.imgui, "ab")
        press(self.imgui, imgui.Key.enter)

    def enter(self) -> None:
        press(self.imgui, imgui.Key.enter)

    def resume(self) -> None:
        io = imgui.get_io()
        for down in (True, False):
            io.add_key_event(imgui.Key.mod_ctrl, down)
            io.add_key_event(imgui.Key.mod_shift, down)
            io.add_key_event(imgui.Key.space, down)
            self.imgui.frames(4)

    def typed(self, name: str) -> bytes:
        sent = self._sent.setdefault(name, [])
        data = b"".join(f.payload for f in sent if f.kind is FrameKind.DATA)
        sent.clear()
        return data

    def close(self) -> None:
        for session in self._sessions.values():
            session.close()


@pytest.fixture
def desk(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[_Display]:
    """Return a restarted Display whose one terminal held half a command before."""
    monkeypatch.setattr(Painter, "paint", Mock())
    imgui_display = RealImguiPopups(monkeypatch)
    imgui_display.declare(_HERE, "here-id")
    imgui_display.declare(OTHER_HUB, "neighbour-id")
    display = _Display(imgui_display, tmp_path / "shown.json", monkeypatch)
    display.show("old")
    display.attach("old")
    display.click("old")
    type_text(imgui_display, "ab")
    assert display.typed("old") == b"ab"
    display.restart()
    display.attach("old")
    display.click("old")
    yield display
    KeyClaims.shared().begin_frame()
    display.close()
    imgui_display.destroy()


def test_enter_alone_does_not_run_the_line_left_behind(desk: _Display) -> None:
    desk.enter()

    assert desk.typed("old") == b""


def test_the_chord_brings_input_back_and_sends_nothing_itself(desk: _Display) -> None:
    desk.type()
    assert desk.typed("old") == b""

    desk.resume()
    assert desk.typed("old") == b""  # nothing is replayed either
    desk.type()

    assert desk.typed("old") == b"ab\r"


def test_a_new_terminal_is_not_paused(desk: _Display) -> None:
    desk.type()  # keys refused by the restored terminal pause nothing else

    desk.show("new", OTHER_HUB)
    desk.attach("new")
    desk.click("new")
    desk.type()

    assert desk.typed("new") == b"ab\r"
    assert desk.typed("old") == b""


def test_every_restored_terminal_waits_for_the_chord(desk: _Display) -> None:
    desk.show("new", OTHER_HUB)
    desk.attach("new")
    desk.restart()
    desk.attach("old")
    desk.attach("new")

    for name in ("old", "new"):
        desk.click(name)
        desk.type()
        assert desk.typed(name) == b""

    desk.resume()  # both are on screen, so one chord answers both notices
    for name in ("old", "new"):
        desk.click(name)
        desk.type()
        assert desk.typed(name) == b"ab\r"


def test_a_screen_sent_again_after_resuming_does_not_pause(desk: _Display) -> None:
    desk.resume()
    desk.type()
    desk.typed("old")
    desk.session("old").receive(Frame(1, FrameKind.DATA, b"$ "))

    desk.session("old").disconnected("link dropped")
    desk.imgui.frames(6)
    desk.attach("old")
    desk.type()

    assert desk.typed("old") == b"ab\r"
