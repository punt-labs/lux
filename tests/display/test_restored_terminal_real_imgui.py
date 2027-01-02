"""A fresh Display pauses every terminal older than itself, and no newer one."""

from __future__ import annotations

import json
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
from tests.display.glfw_keyboard import GlfwKeyboard
from tests.display.real_imgui_popups import OTHER_HUB, RealImguiPopups
from tests.display.test_room_naming_real_imgui import press, type_text

if TYPE_CHECKING:
    from collections.abc import Iterator

_HERE = HubId("hub.example.com", 4242)


class _Display:
    """A daemon's terminals across Displays, and what each shell was sent."""

    def __init__(
        self, imgui_display: RealImguiPopups, patch: pytest.MonkeyPatch
    ) -> None:
        self.imgui, self._patch = imgui_display, patch
        self.keyboard = GlfwKeyboard()
        self._now = 1000.0
        self._born: dict[str, float] = {}
        self._sent: dict[str, list[Frame]] = {}
        self._sessions: dict[str, RemoteSession] = {}
        self._hub = _HERE
        self.restart()

    def restart(self) -> None:
        """Replace everything a Display process holds; nothing is left on disk."""
        self.close()
        self._sessions = {}
        self._now += 60.0
        self._pauses = InputPauses(clock=lambda: self._now)
        self._pools = RemotePools(Handoff.detached(), self._pauses)
        self._patch.setattr(RemoteSessions, "_pools", self._pools)
        self._patch.setattr(RemoteSessions, "get", self.session)
        self._pools.identified(self._hub, "here-id")

    def restart_hub(self, instance_id: str = "here-id") -> None:
        """Replace the owning Hub's process; its daemon and terminals live on."""
        self.close()
        self._sessions = {}
        self._hub = HubId(self._hub.hostname, self._hub.pid + 1)
        self._pools.identified(self._hub, instance_id)

    def discard(self, name: str) -> None:
        """Type at ``name`` while its screen cannot take keys."""
        self.session(name).disconnected("gone")
        self.imgui.frames(2)
        self.type()
        self.imgui.frames(2)

    def session(self, name: str) -> RemoteSession:
        if name not in self._sessions:
            sent = self._sent.setdefault(name, [])
            self._sessions[name] = RemoteSession(
                name,
                sent.append,
                host=name,
                pauses=self._pauses.for_hub(self._hub),
            )
        return self._sessions[name]

    def show(self, name: str, hub: HubId = _HERE) -> None:
        spec = {"kind": "terminal", "id": f"t-{name}", "session": name}
        self.imgui.show_wire(name, spec, hub=hub, end_action="owner")
        self.imgui.frames(2)

    def attach(self, name: str) -> None:
        """Answer ``name``'s attach, as the daemon that started it does."""
        data = encode_binary(tracked_terminal(20, 4))
        session = self.session(name)
        self._now += 1.0
        born = self._born.setdefault(name, self._now - 0.5)
        session.request(1)
        session.attached(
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
                "age_s": self._now - born,
            }
        )
        session.receive(Frame(1, FrameKind.SNAPSHOT, data))
        self.imgui.frames(6)

    def send_again(self, name: str) -> None:
        """Send ``name``'s screen again on its stream, as a resize makes it."""
        data = encode_binary(tracked_terminal(20, 4))
        reset = {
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
        payload = json.dumps(reset).encode()
        session = self.session(name)
        session.receive(Frame(1, FrameKind.SNAPSHOT_START, payload))
        session.receive(Frame(1, FrameKind.SNAPSHOT, data))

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

    def keys(self, events: str) -> None:
        """Deliver ``events``, drawing a frame at each ``|``, then a few more."""
        for batch in events.split("|"):
            self.keyboard.send(batch)
            self.imgui.frames(1)
        self.imgui.frames(6)

    def typed(self, name: str) -> bytes:
        sent = self._sent.setdefault(name, [])
        data = b"".join(f.payload for f in sent if f.kind is FrameKind.DATA)
        sent.clear()
        return data

    def close(self) -> None:
        for session in self._sessions.values():
            session.close()


@pytest.fixture
def desk(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Display]:
    """Return a fresh Display whose one terminal already holds half a command."""
    monkeypatch.setattr(Painter, "paint", Mock())
    imgui_display = RealImguiPopups(monkeypatch)
    imgui_display.declare(_HERE, "here-id")
    imgui_display.declare(OTHER_HUB, "neighbour-id")
    display = _Display(imgui_display, monkeypatch)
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


@pytest.mark.parametrize(("first", "peer"), [("old", "other"), ("other", "old")])
def test_resuming_one_restored_terminal_leaves_its_peer_paused(
    desk: _Display, first: str, peer: str
) -> None:
    desk.show("other", OTHER_HUB)
    desk.attach("other")
    desk.restart()
    desk.attach("old")
    desk.attach("other")

    desk.click(first)
    desk.resume()
    assert (desk.typed(first), desk.typed(peer)) == (b"", b"")
    desk.type()
    assert (desk.typed(first), desk.typed(peer)) == (b"ab\r", b"")

    desk.click(peer)
    desk.type()
    assert desk.typed(peer) == b""  # still waiting for its own chord
    desk.resume()
    assert (desk.typed(first), desk.typed(peer)) == (b"", b"")
    desk.type()
    assert (desk.typed(first), desk.typed(peer)) == (b"", b"ab\r")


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


def test_an_idle_hub_restart_does_not_pause_a_resumed_terminal(desk: _Display) -> None:
    desk.resume()

    desk.restart_hub()
    desk.attach("old")
    desk.click("old")
    desk.type()

    assert desk.typed("old") == b"ab\r"


def test_a_hub_restart_does_not_lift_a_pause(desk: _Display) -> None:
    desk.restart_hub()
    desk.attach("old")
    desk.click("old")
    desk.type()

    assert desk.typed("old") == b""


def test_keys_lost_to_a_new_terminal_keep_it_paused_across_a_hub_restart(
    desk: _Display,
) -> None:
    desk.show("new")
    desk.attach("new")
    desk.click("new")
    desk.discard("new")

    desk.restart_hub()
    desk.attach("new")
    desk.click("new")
    desk.enter()

    assert desk.typed("new") == b""


@pytest.mark.parametrize("instance_id", ["another-id", ""])
def test_another_hub_instance_on_the_host_inherits_no_resume(
    desk: _Display, instance_id: str
) -> None:
    desk.resume()

    desk.restart_hub(instance_id)
    desk.attach("old")
    desk.click("old")
    desk.type()

    assert desk.typed("old") == b""


def strike_before_its_character(desk: _Display) -> None:
    """Press a letter, then Enter, as an input method still composing does."""
    for key in (imgui.Key.a, imgui.Key.enter):
        press(desk.imgui, key)


def test_keys_still_waiting_survive_a_screen_sent_again(desk: _Display) -> None:
    desk.resume()
    desk.typed("old")
    strike_before_its_character(desk)
    assert desk.typed("old") == b""

    desk.send_again("old")
    imgui.get_io().add_input_character(ord("a"))
    desk.imgui.frames(3)

    assert desk.typed("old") == b"a\r"


def test_keys_still_waiting_when_the_link_drops_pause(desk: _Display) -> None:
    desk.resume()
    desk.typed("old")
    strike_before_its_character(desk)

    desk.session("old").disconnected("gone")
    desk.imgui.frames(2)
    desk.attach("old")
    desk.enter()

    assert desk.typed("old") == b""


@pytest.mark.parametrize(
    "events",
    [
        "+ctrl +shift | +space -space -shift -ctrl",
        "+shift +ctrl | +space -ctrl -shift -space",
        "+ctrl +shift | +space -shift -ctrl -space",
        "+ctrl +shift +space -ctrl -shift -space",
    ],
)
def test_space_struck_under_both_modifiers_resumes(desk: _Display, events: str) -> None:
    desk.keys(events)

    desk.type()

    assert desk.typed("old") == b"ab\r"


@pytest.mark.parametrize(
    "events",
    [
        "+ctrl +shift | -shift +space -space -ctrl",
        "+ctrl +shift | -ctrl +space -space -shift",
        "+ctrl +shift | -shift -ctrl +space -space",
        "+ctrl +shift -shift +space -space -ctrl",
        "+space +ctrl +shift -space -shift -ctrl",
        "+ctrl +space +shift -space -shift -ctrl",
        "+shift | +space +ctrl -space -ctrl -shift",
    ],
    ids=[
        "shift-up-first",
        "ctrl-up-first",
        "both-up-first",
        "shift-up-first-in-one-frame",
        "space-first",
        "space-before-shift",
        "space-before-ctrl",
    ],
)
def test_space_struck_without_both_modifiers_does_not_resume(
    desk: _Display, events: str
) -> None:
    desk.keys(events)

    desk.type()

    assert desk.typed("old") == b""
