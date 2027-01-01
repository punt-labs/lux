"""A lost terminal keeps its space and its keys: typing never moves hosts."""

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
from punt_lux.display.terminal.remote_phase import RemotePhase
from punt_lux.display.terminal.remote_pools import RemotePools
from punt_lux.display.terminal.remote_sessions import RemoteSessions
from punt_lux.display.tiling.tile_action import TileAction
from punt_lux.wire.model.identity import HubId, HubScopedKey
from punt_lux.wire.stream.frames import Frame, FrameKind
from tests.display.real_imgui_popups import OTHER_HUB, RealImguiPopups
from tests.display.test_room_naming_real_imgui import press, type_text

if TYPE_CHECKING:
    from collections.abc import Iterator

_HERE = HubId("hub.example.com", 4242)
_RESTARTED = HubId("hub.example.com", 5151)
_NEIGHBOUR = HubId("hub.example.com", 6000)  # another Hub on the same host


class _Shells:
    """Two hosts' terminals tiled side by side, and what each shell was sent."""

    def __init__(self, display: RealImguiPopups, pauses: InputPauses) -> None:
        self.display, self._pauses = display, pauses
        self._sent: dict[str, list[Frame]] = {}
        self._sessions: dict[str, RemoteSession] = {}

    def session(self, name: str) -> RemoteSession:
        if name not in self._sessions:
            sent = self._sent.setdefault(name, [])
            self._sessions[name] = RemoteSession(
                name,
                sent.append,
                host=name,
                pauses=self._pauses.for_hub(HubId.stub()),
            )
            self._sessions[name]._phase = RemotePhase.READY
        return self._sessions[name]

    def show(self, frame: str, hub: HubId, session: str = "") -> None:
        spec = {"kind": "terminal", "id": f"t-{frame}", "session": session or frame}
        self.display.show_wire(frame, spec, hub=hub, end_action="owner")
        self.display.frames(6)

    def lose_here(self) -> None:
        """Sweep the first host's scenes, as the other Hub's manifest does."""
        self.display.manifest(OTHER_HUB, ("there",), {OTHER_HUB})
        self.display.frames(6)

    def type(self) -> None:
        type_text(self.display, "ab")
        press(self.display, imgui.Key.enter)

    def resume(self) -> None:
        io = imgui.get_io()
        for down in (True, False):
            io.add_key_event(imgui.Key.mod_ctrl, down)
            io.add_key_event(imgui.Key.mod_shift, down)
            io.add_key_event(imgui.Key.space, down)
            self.display.frames(4)

    def typed(self, name: str) -> bytes:
        sent = self._sent.setdefault(name, [])
        data = b"".join(f.payload for f in sent if f.kind is FrameKind.DATA)
        sent.clear()
        return data

    def width(self, frame: str) -> float:
        return float(self.display.frame_window(frame).size.x)

    def click_at(self, x: float, y: float) -> None:
        io = imgui.get_io()
        io.add_mouse_pos_event(x, y)
        self.display.frames(2)
        io.add_mouse_button_event(0, True)
        self.display.frames(2)
        io.add_mouse_button_event(0, False)
        self.display.frames(3)

    def close(self) -> None:
        for session in self._sessions.values():
            session.close()


@pytest.fixture
def shells(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Shells]:
    monkeypatch.setattr(Painter, "paint", Mock())
    display = RealImguiPopups(monkeypatch)
    display.declare(_HERE, "here-id")
    display.declare(_RESTARTED, "here-id")
    display.declare(_NEIGHBOUR, "neighbour-id")
    pauses = InputPauses()
    desk = _Shells(display, pauses)
    pools = RemotePools(Handoff.detached(), pauses)
    monkeypatch.setattr(RemoteSessions, "_pools", pools)
    monkeypatch.setattr(RemoteSessions, "get", desk.session)
    desk.show("there", OTHER_HUB)
    desk.show("here", _HERE)
    display.click_in("here", dx=60, dy=60)
    desk.type()
    assert desk.typed("here") == b"ab\r"
    assert desk.typed("there") == b""
    yield desk
    KeyClaims.shared().begin_frame()
    desk.close()
    display.destroy()


def test_typing_without_a_click_reaches_neither_shell(shells: _Shells) -> None:
    shells.lose_here()

    shells.type()

    assert shells.typed("there") == b""
    assert shells.typed("here") == b""


def test_the_lost_terminal_keeps_its_space(shells: _Shells) -> None:
    before = shells.width("there")

    shells.lose_here()

    assert shells.width("there") == before


def test_a_click_on_the_old_position_keeps_the_keys_there(shells: _Shells) -> None:
    window = shells.display.frame_window("here")
    x, y = window.pos.x + 60, window.pos.y + 60
    shells.lose_here()

    shells.click_at(x, y)
    shells.type()

    assert shells.typed("there") == b""
    assert shells.typed("here") == b""


def test_a_click_on_the_other_terminal_moves_typing_there(shells: _Shells) -> None:
    shells.lose_here()

    shells.display.click_in("there", dx=60, dy=60)
    shells.type()

    assert shells.typed("there") == b"ab\r"


def test_a_restarted_hub_takes_the_space_and_the_keys_back(shells: _Shells) -> None:
    before = shells.width("there")
    shells.lose_here()
    shells.type()

    shells.show("here", _RESTARTED)
    assert shells.typed("here") == b""  # nothing typed while lost is replayed
    shells.type()
    assert shells.typed("here") == b""  # nor does the rest of the command go

    shells.resume()
    assert shells.typed("here") == b""  # the chord itself sends nothing
    shells.type()

    assert shells.typed("here") == b"ab\r"
    assert shells.width("there") == before


def test_a_return_leaves_a_deliberate_choice_alone(shells: _Shells) -> None:
    shells.lose_here()
    shells.display.click_in("there", dx=60, dy=60)

    shells.show("here", _RESTARTED)
    shells.type()

    assert shells.typed("there") == b"ab\r"
    assert shells.typed("here") == b""


@pytest.mark.parametrize("key", [imgui.Key.enter, imgui.Key.backspace])
def test_a_key_held_and_repeating_across_a_return_reaches_no_shell(
    shells: _Shells, key: imgui.Key
) -> None:
    shells.lose_here()
    imgui.get_io().add_key_event(key, True)
    shells.display.frames(30)

    shells.show("here", _RESTARTED)
    shells.display.frames(30)
    imgui.get_io().add_key_event(key, False)
    shells.display.frames(4)
    shells.type()

    assert (shells.typed("here"), shells.typed("there")) == (b"", b"")


def test_the_same_hub_reconnecting_brings_the_terminal_back(shells: _Shells) -> None:
    shells.lose_here()

    shells.show("here", _HERE)
    shells.type()

    assert shells.typed("here") == b"ab\r"


def test_a_removal_by_the_live_hub_frees_the_space(shells: _Shells) -> None:
    before = shells.width("there")

    shells.display.remove_scene("here", _HERE)
    shells.display.frames(6)

    assert shells.width("there") > before


def test_the_live_hub_omitting_a_lost_terminal_frees_its_space(
    shells: _Shells,
) -> None:
    before = shells.width("there")
    shells.lose_here()

    shells.display.manifest(_HERE, (), {_HERE, OTHER_HUB})
    shells.display.frames(6)

    assert shells.width("there") > before


def test_closing_a_lost_terminal_frees_its_space(shells: _Shells) -> None:
    before = shells.width("there")
    shells.lose_here()

    shells.display.layout.apply(TileAction.CLOSE)
    shells.display.frames(6)

    assert shells.width("there") > before


@pytest.mark.parametrize("arrangement", ["tiled", "floated", "untiled"])
def test_no_key_of_any_kind_reaches_the_other_shell(
    shells: _Shells, arrangement: str
) -> None:
    if arrangement == "floated":
        shells.display.layout.apply(TileAction.TOGGLE_FLOAT)
    elif arrangement == "untiled":
        shells.display.untile()
    shells.display.frames(6)
    shells.typed("here")
    shells.typed("there")

    shells.lose_here()
    for key in (imgui.Key.up_arrow, imgui.Key.home, imgui.Key.f5, imgui.Key.tab):
        press(shells.display, key)
    io = imgui.get_io()
    for down in (True, False):
        io.add_key_event(imgui.Key.mod_ctrl, down)
        io.add_key_event(imgui.Key.c, down)
        shells.display.frames(3)
    shells.type()

    assert shells.display.focused_window_name().split("/")[0].endswith("\x1fhere")
    assert shells.typed("there") == b""
    assert shells.typed("here") == b""


def test_a_restarted_hub_shown_before_any_sweep_replaces_in_place(
    shells: _Shells,
) -> None:
    before = shells.width("there")
    shells.display.click_in("there", dx=60, dy=60)

    shells.show("here", _RESTARTED)
    shells.type()

    assert shells.typed("there") == b"ab\r"
    assert shells.typed("here") == b""
    assert shells.width("there") == before


@pytest.mark.parametrize(
    "newcomer", [_NEIGHBOUR, HubId("hub.example.com", 7000)], ids=["other", "no-id"]
)
def test_another_hub_on_the_host_never_replaces_a_lost_terminal(
    shells: _Shells, newcomer: HubId
) -> None:
    """The same host and frame id do not make two Hubs one."""
    lost, twin = HubScopedKey(_HERE, "here"), HubScopedKey(newcomer, "here")
    shells.show("here", newcomer, session="twin")
    shells.display.layout.raised(lost)
    shells.display.frames(6)
    shells.display.manifest(OTHER_HUB, ("there",), {OTHER_HUB, newcomer})
    shells.display.frames(6)

    shells.show("here", newcomer, session="twin")
    shells.type()

    assert shells.display.holds(lost)
    assert shells.display.holds(twin)
    assert shells.display.layout.selected == lost
    assert [shells.typed(name) for name in ("here", "there", "twin")] == [b""] * 3


def test_a_restart_beside_a_same_host_hub_replaces_only_its_own(
    shells: _Shells,
) -> None:
    lost = HubScopedKey(_HERE, "here")
    shells.show("here", _NEIGHBOUR, session="twin")
    shells.display.layout.raised(lost)
    shells.display.frames(6)
    shells.display.manifest(OTHER_HUB, ("there",), {OTHER_HUB, _NEIGHBOUR})
    shells.display.frames(6)

    shells.show("here", _RESTARTED)
    shells.type()

    assert not shells.display.holds(lost)
    assert shells.display.holds(HubScopedKey(_NEIGHBOUR, "here"))
    assert shells.display.layout.selected == HubScopedKey(_RESTARTED, "here")
    assert shells.typed("here") == b"ab\r"
    assert shells.typed("twin") == b""


@pytest.mark.parametrize("swept", [True, False], ids=["swept", "not-yet-swept"])
def test_a_return_keeps_the_keys_behind_a_selected_document(
    shells: _Shells, swept: bool
) -> None:
    shells.display.show_wire(
        "doc", {"kind": "text", "id": "doc-t", "content": "x"}, hub=OTHER_HUB
    )
    shells.display.frames(6)
    shells.display.layout.raised(HubScopedKey(OTHER_HUB, "doc"))
    shells.display.frames(6)
    shells.type()
    assert shells.typed("here") == b"ab\r"
    if swept:
        shells.display.manifest(OTHER_HUB, ("there", "doc"), {OTHER_HUB})
        shells.display.frames(6)

    shells.show("here", _RESTARTED)
    shells.type()

    assert shells.typed("there") == b""
    assert shells.typed("here") == b"ab\r"
    assert shells.display.layout.selected == HubScopedKey(OTHER_HUB, "doc")


def test_a_close_before_any_manifest_frees_a_departed_hubs_terminal(
    shells: _Shells,
) -> None:
    before = shells.width("there")
    shells.display.depart(_HERE, {OTHER_HUB})
    shells.display.frames(6)

    shells.display.layout.apply(TileAction.CLOSE)
    shells.display.frames(6)

    assert shells.display.queued == []
    assert [(e.hub_token, e.element_id) for e in shells.display.placements] == [
        (OTHER_HUB.wire_token, "there"),
        (_HERE.wire_token, "here"),
    ]
    assert shells.width("there") > before


def test_a_lone_departed_hubs_terminal_reads_nothing(shells: _Shells) -> None:
    shells.display.depart(_HERE, set())
    shells.display.frames(6)

    shells.type()

    assert shells.typed("here") == b""
    assert shells.typed("there") == b""


def test_a_hub_still_connected_elsewhere_keeps_its_terminal(shells: _Shells) -> None:
    shells.display.depart(_HERE, {_HERE, OTHER_HUB})
    shells.display.frames(6)

    shells.type()

    assert shells.typed("here") == b"ab\r"


def test_a_restart_nothing_was_typed_across_needs_no_recovery(
    shells: _Shells,
) -> None:
    shells.lose_here()

    shells.show("here", _RESTARTED)
    shells.type()

    assert shells.typed("here") == b"ab\r"


@pytest.mark.parametrize(
    "phase", [RemotePhase.DISCONNECTED, RemotePhase.CONNECTING, RemotePhase.SNAPSHOT]
)
def test_typing_through_a_reattach_sends_no_part_of_the_command(
    shells: _Shells, phase: RemotePhase
) -> None:
    session = shells.session("here")
    session._phase = phase
    type_text(shells.display, "rm -rf /tmp/")

    session._phase = RemotePhase.READY
    type_text(shells.display, "scratch")
    press(shells.display, imgui.Key.enter)

    assert shells.typed("here") == b""
    assert shells.typed("there") == b""


def test_keys_read_on_the_first_ready_frames_are_not_sent(shells: _Shells) -> None:
    session = shells.session("here")
    session.disconnected("gone")
    shells.display.frames(3)
    session._phase = RemotePhase.READY
    imgui.get_io().add_input_character(ord("x"))
    shells.display.frames(1)

    shells.display.frames(3)
    shells.type()

    assert shells.typed("here") == b""


def test_a_key_held_across_the_reattach_does_not_repeat_into_the_shell(
    shells: _Shells,
) -> None:
    session = shells.session("here")
    session.disconnected("gone")
    io = imgui.get_io()
    io.add_key_event(imgui.Key.enter, True)
    shells.display.frames(3)
    session._phase = RemotePhase.READY

    shells.display.frames(90)  # well past ImGui's repeat delay
    io.add_key_event(imgui.Key.enter, False)
    shells.display.frames(3)

    assert shells.typed("here") == b""


def test_a_loss_pauses_the_other_shell_too(shells: _Shells) -> None:
    shells.lose_here()
    shells.type()

    shells.display.click_in("there", dx=60, dy=60)
    shells.type()
    assert shells.typed("there") == b""

    shells.resume()
    assert shells.typed("there") == b""
    shells.type()
    assert shells.typed("there") == b"ab\r"


@pytest.mark.parametrize(("first", "peer"), [("here", "there"), ("there", "here")])
def test_resuming_after_a_loss_never_resumes_the_other_shell(
    shells: _Shells, first: str, peer: str
) -> None:
    shells.display.click_in("here", dx=60, dy=60)
    shells.type()
    shells.typed("here")
    shells.session("here").disconnected("gone")
    shells.session("here")._phase = RemotePhase.READY
    shells.display.frames(6)

    shells.display.click_in(first, dx=60, dy=60)
    shells.resume()
    assert (shells.typed(first), shells.typed(peer)) == (b"", b"")
    shells.type()
    assert (shells.typed(first), shells.typed(peer)) == (b"ab\r", b"")

    shells.display.click_in(peer, dx=60, dy=60)
    shells.type()
    assert shells.typed(peer) == b""  # still waiting for its own chord
    shells.resume()
    assert (shells.typed(first), shells.typed(peer)) == (b"", b"")
    shells.type()
    assert (shells.typed(first), shells.typed(peer)) == (b"", b"ab\r")


def test_input_no_output_followed_pauses_at_a_disconnect(shells: _Shells) -> None:
    session = shells.session("here")
    shells.type()
    assert shells.typed("here") == b"ab\r"

    session.disconnected("gone")
    session._phase = RemotePhase.READY
    shells.display.frames(6)
    shells.type()

    assert shells.typed("here") == b""


def test_answered_input_needs_no_recovery_after_a_disconnect(shells: _Shells) -> None:
    session = shells.session("here")
    shells.type()
    session.receive(Frame(session.channel, FrameKind.DATA, b"ok"))
    shells.typed("here")

    session.disconnected("gone")
    session._phase = RemotePhase.READY
    shells.display.frames(6)
    shells.type()

    assert shells.typed("here") == b"ab\r"


def test_escaping_the_keys_panel_beside_a_lost_terminal_pauses_nothing(
    shells: _Shells,
) -> None:
    shells.session("there").disconnected("gone")
    shells.display.frames(4)
    press(shells.display, imgui.Key.k, chord=True)
    shells.display.frames(6)

    press(shells.display, imgui.Key.escape)

    shells.display.click_in("here", dx=60, dy=60)
    shells.type()
    assert shells.typed("here") == b"ab\r"


def _exit(shells: _Shells, name: str) -> None:
    """End ``name``'s program, leaving its screen up, with the keyboard."""
    shells.session(name).receive(Frame(1, FrameKind.CLOSE, b'{"reason": "exited"}'))
    shells.display.frames(4)
    assert shells.session(name).phase is RemotePhase.EXITED


def test_typing_into_an_exited_screen_pauses_every_terminal(shells: _Shells) -> None:
    _exit(shells, "here")

    shells.type()
    shells.display.click_in("there", dx=60, dy=60)
    shells.type()

    assert shells.typed("there") == b""


def test_pasting_into_an_exited_screen_pauses_every_terminal(shells: _Shells) -> None:
    imgui.set_clipboard_text("pasted")
    _exit(shells, "here")

    press(shells.display, imgui.Key.v, chord=True)
    shells.display.click_in("there", dx=60, dy=60)
    shells.type()

    assert shells.typed("there") == b""


def test_pasting_nothing_into_an_exited_screen_pauses_nothing(shells: _Shells) -> None:
    imgui.set_clipboard_text("")
    _exit(shells, "here")

    press(shells.display, imgui.Key.v, chord=True)
    shells.display.click_in("there", dx=60, dy=60)
    shells.type()

    assert shells.typed("there") == b"ab\r"


@pytest.mark.parametrize("key", [imgui.Key.c, imgui.Key.w])
def test_a_chord_at_an_exited_screen_pauses_nothing(
    shells: _Shells, key: imgui.Key
) -> None:
    _exit(shells, "here")

    press(shells.display, key, chord=True)
    shells.display.click_in("there", dx=60, dy=60)
    shells.type()

    assert shells.typed("there") == b"ab\r"
