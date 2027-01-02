"""Every way out of an open name field, on a real ImGui display."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final
from unittest.mock import Mock

import pytest
from imgui_bundle import imgui

from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.live_context import LiveContext
from punt_lux.display.room_strip import RoomStrip
from punt_lux.display.terminal.painter import Painter
from punt_lux.display.terminal.remote import RemoteSession
from punt_lux.display.terminal.remote_phase import RemotePhase
from punt_lux.display.terminal.remote_sessions import RemoteSessions
from punt_lux.display.tiling.tile_action import MoveToRoom, SwitchRoom, TileAction
from punt_lux.wire.model.elements.button import ButtonElement
from punt_lux.wire.stream.frames import FrameKind
from tests.display.real_imgui_popups import RealImguiPopups
from tests.display.test_room_naming_real_imgui import open_field, press, type_text
from tests.display_picker.menus import HUB, services

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.wire.model.event_protocol import Event
    from punt_lux.wire.stream.frames import Frame


@final
class _Desk:
    """A display, the bar it last painted, and what its terminals received."""

    display: RealImguiPopups
    strips: list[RoomStrip]
    presses: list[object]
    go: tuple[float, float]  # a point on the Go button, as last drawn
    _sent: dict[str, list[Frame]]
    _sessions: dict[str, RemoteSession]

    def __new__(cls, monkeypatch: pytest.MonkeyPatch) -> Self:
        self = super().__new__(cls)
        self._sent = {}
        self._sessions = {}
        self.strips = []
        self.presses = []
        fire = ButtonElement.fire

        def pressing(elem: ButtonElement, event: Event) -> None:
            self.presses.append(event)
            fire(elem, event)

        monkeypatch.setattr(ButtonElement, "fire", pressing)
        self.go = (0.0, 0.0)
        button = imgui.button

        def placing(label: str, size: imgui.ImVec2 | None = None) -> bool:
            pressed = button(label) if size is None else button(label, size)
            if label.startswith("Go"):
                low = imgui.get_item_rect_min()
                self.go = (low.x + 4, low.y + 4)
            return pressed

        monkeypatch.setattr(imgui, "button", placing)
        paint = RoomStrip.paint

        def recording(strip: RoomStrip, draw: object) -> None:
            self.strips[:] = [strip]
            paint(strip, draw)

        monkeypatch.setattr(RoomStrip, "paint", recording)
        monkeypatch.setattr(Painter, "paint", Mock())
        monkeypatch.setattr(RemoteSessions, "get", self._session)
        self.display = RealImguiPopups(monkeypatch)
        return self

    def _session(self, name: str) -> RemoteSession:
        if name not in self._sessions:
            sent = self._sent.setdefault(name, [])
            session = RemoteSession(name, sent.append, host="okinos")
            session._phase = RemotePhase.READY  # as after the daemon's snapshot
            self._sessions[name] = session
        return self._sessions[name]

    def terminal(self, frame: str) -> None:
        self.display.show_wire(
            frame, {"kind": "terminal", "id": f"{frame}-t", "session": frame}
        )
        self.display.frames(6)

    def button(self, frame: str) -> None:
        self.display.show_wire(frame, {"kind": "button", "id": "go", "label": "Go"})
        self.display.frames(6)

    def work_in(self, frame: str) -> None:
        self.display.click_in(frame, dx=60, dy=60)
        self.typed(frame)

    def typed(self, name: str) -> bytes:
        sent = self._sent.setdefault(name, [])
        data = b"".join(f.payload for f in sent if f.kind is FrameKind.DATA)
        sent.clear()
        return data

    def chip(self, number: int) -> tuple[float, float]:
        """Return a point on Room ``number``'s chip, as last painted."""
        strip = self.strips[0]
        chip = next(c for c in strip._chips if c.room.number == number)
        return (chip.left + 6, strip._origin.y + 10)

    def click(self, at: tuple[float, float], *, times: int = 1) -> None:
        io = imgui.get_io()
        io.add_mouse_pos_event(*at)
        self.display.frames(2)
        for _ in range(times):
            for down in (True, False):
                io.add_mouse_button_event(0, down)
                self.display.frames(1)
        self.display.frames(4)

    def press_button(self, at: tuple[float, float], button: int) -> None:
        """Press and release mouse ``button`` at ``at``."""
        io = imgui.get_io()
        io.add_mouse_pos_event(*at)
        self.display.frames(2)
        for down in (True, False):
            io.add_mouse_button_event(button, down)
            self.display.frames(2)
        self.display.frames(4)

    def chord(self, key: imgui.Key, *, alt: bool = False) -> None:
        io = imgui.get_io()
        mods = [imgui.Key.mod_ctrl]
        if not io.config_mac_osx_behaviors:
            mods.append(imgui.Key.mod_shift)
        keys = [*mods, imgui.Key.mod_alt, key] if alt else [*mods, key]
        for each in keys:
            io.add_key_event(each, True)
        self.display.frames(2)
        for each in reversed(keys):
            io.add_key_event(each, False)
        self.display.frames(6)

    def name_room_1(self) -> None:
        """Double-click the current Room's chip and type into the field."""
        self.click(self.chip(1), times=2)
        assert self.display.layout.editing.room.is_naming
        type_text(self.display, "Deploys")

    def panel(self, ident: str) -> tuple[float, float]:
        window = next(
            w for w in LiveContext().windows if w.name.endswith(ident) and w.active
        )
        return (window.pos.x + window.size.x / 2, window.pos.y + window.size.y - 12)

    @property
    def docked(self) -> int:
        return len(self.display._server._scenes.docked_frames())

    @property
    def room(self) -> int:
        return self.display.layout.current_room

    def close(self) -> None:
        KeyClaims.shared().begin_frame()
        for session in self._sessions.values():
            session.close()
        self.display.destroy()


@pytest.fixture
def desk(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Desk]:
    rig = _Desk(monkeypatch)
    yield rig
    rig.close()


def _dock(desk: _Desk, frame: str) -> None:
    desk.work_in(frame)
    desk.display.layout.apply(TileAction.DOCK_FRAME)
    desk.display.frames(4)
    assert desk.docked == 1


def test_a_double_click_on_another_chip_names_that_room(desk: _Desk) -> None:
    desk.terminal("left")
    desk.terminal("spare")
    _dock(desk, "spare")
    open_field(desk.display)
    type_text(desk.display, "Deploys")

    desk.click(desk.chip(2), times=2)

    assert (desk.room, desk.display.layout.editing.room.is_naming, desk.docked) == (
        2,
        True,
        1,
    )


def test_a_double_click_in_a_narrow_bar_names_the_room_clicked(desk: _Desk) -> None:
    desk.terminal("left")
    desk.terminal("spare")
    _dock(desk, "spare")
    desk.display.layout._layout.rooms.room(1).rename("Twenty four letters here")
    imgui.get_io().display_size = imgui.ImVec2(300, 600)
    desk.display.frames(4)

    desk.click(desk.chip(2), times=2)

    assert (desk.room, desk.display.layout.editing.room.is_naming, desk.docked) == (
        2,
        True,
        1,
    )


def test_leaving_by_a_panel_leaves_the_panel_the_keyboard(desk: _Desk) -> None:
    desk.terminal("left")
    desk.chord(imgui.Key.k)
    desk.work_in("left")
    desk.name_room_1()

    desk.click(desk.panel("###keys"))
    type_text(desk.display, "ls")

    assert not desk.display.layout.editing.room.is_naming
    assert desk.display.focused_window_name().endswith("###keys")
    assert desk.typed("left") == b""


@pytest.mark.parametrize("field_open", [False, True])
def test_leaving_by_a_button_presses_it_once(desk: _Desk, field_open: bool) -> None:
    desk.terminal("left")
    desk.button("right")
    desk.work_in("left")
    if field_open:
        desk.name_room_1()

    desk.click(desk.go)

    assert (desk.display.layout.editing.room.is_naming, len(desk.presses)) == (False, 1)


def test_leaving_by_another_terminal_gives_it_the_keyboard(desk: _Desk) -> None:
    desk.terminal("left")
    desk.terminal("right")
    desk.work_in("left")
    desk.name_room_1()

    desk.display.click_in("right", dx=60, dy=60)
    desk.typed("right")
    type_text(desk.display, "ls")

    assert (desk.typed("left"), desk.typed("right")) == (b"", b"ls")


def test_leaving_by_another_room_gives_its_terminal_the_keyboard(desk: _Desk) -> None:
    desk.terminal("left")
    desk.terminal("right")
    desk.work_in("right")
    desk.display.layout.apply(MoveToRoom(2))
    desk.display.frames(4)
    desk.work_in("left")
    desk.name_room_1()

    desk.click(desk.chip(2))
    desk.typed("right")
    type_text(desk.display, "ls")

    assert (desk.typed("left"), desk.typed("right")) == (b"", b"ls")


@pytest.mark.parametrize(
    ("key", "alt", "panel"),
    [(imgui.Key.k, False, "###keys"), (imgui.Key.enter, True, "###new-terminal")],
)
def test_a_panel_opened_over_the_field_takes_the_keys(
    desk: _Desk, key: imgui.Key, alt: bool, panel: str
) -> None:
    desk.display._server._menus.replace_callback_menus(services(atlas=("bash",)), HUB)
    desk.terminal("left")
    desk.work_in("left")
    open_field(desk.display)

    desk.chord(key, alt=alt)
    type_text(desk.display, "ls")

    assert not desk.display.layout.editing.room.is_naming
    assert panel in desk.display.focused_window_name()
    assert desk.typed("left") == b""


def test_the_undock_chord_cancels_the_field(desk: _Desk) -> None:
    desk.terminal("left")
    desk.terminal("spare")
    _dock(desk, "spare")
    open_field(desk.display)

    desk.chord(imgui.Key.s)

    assert (desk.display.layout.editing.room.is_naming, desk.docked) == (False, 0)


def test_a_chord_that_switches_rooms_cancels_the_field(desk: _Desk) -> None:
    desk.terminal("left")
    open_field(desk.display)

    desk.display.layout.apply(SwitchRoom(2))
    desk.display.frames(3)

    assert (desk.room, desk.display.layout.editing.room.is_naming) == (2, False)


@pytest.mark.parametrize("how", ["typed", "pasted"])
def test_the_limit_counts_characters_not_bytes(desk: _Desk, how: str) -> None:
    desk.terminal("left")
    text = "Déploiements 🚀🚀 été très chargé"
    open_field(desk.display)

    if how == "typed":
        type_text(desk.display, text)
    else:
        imgui.set_clipboard_text(text)
        io = imgui.get_io()
        for down in (True, False):
            io.add_key_event(imgui.Key.mod_ctrl, down)
            io.add_key_event(imgui.Key.v, down)
            desk.display.frames(3)

    field = desk.display.layout.editing.room.name_field
    assert field is not None
    assert field.text == text[:24]


def test_return_after_the_field_closes_reaches_the_terminal(desk: _Desk) -> None:
    desk.terminal("left")
    desk.work_in("left")
    open_field(desk.display)
    press(desk.display, imgui.Key.escape)

    press(desk.display, imgui.Key.enter)

    assert desk.typed("left") == b"\r"


@pytest.mark.parametrize("button", [1, 2], ids=["right", "middle"])
@pytest.mark.parametrize("pressed", ["left", "right"], ids=["selected", "other"])
def test_another_button_on_a_terminal_cancels_the_field(
    desk: _Desk, pressed: str, button: int
) -> None:
    desk.terminal("left")
    desk.terminal("right")
    desk.work_in("left")
    desk.name_room_1()
    window = desk.display.frame_window(pressed)

    desk.press_button((window.pos.x + 60, window.pos.y + 60), button)
    desk.typed("left")
    desk.typed("right")
    type_text(desk.display, "ls")

    selected = desk.display.layout.selected
    assert selected is not None
    other = "left" if selected.local == "right" else "right"
    assert not desk.display.layout.editing.room.is_naming
    assert desk.display.layout.room_entries()[0].name == ""
    assert (desk.typed(selected.local), desk.typed(other)) == (b"ls", b"")


def test_a_right_press_on_another_room_still_moves_the_frame_there(
    desk: _Desk,
) -> None:
    desk.terminal("left")
    desk.terminal("right")
    desk.work_in("right")
    desk.name_room_1()

    desk.press_button(desk.chip(2), 1)

    assert not desk.display.layout.editing.room.is_naming
    assert desk.display.layout.room_of(desk.display.key("right")) == 2


def test_a_right_press_inside_the_field_keeps_it_open(desk: _Desk) -> None:
    desk.terminal("left")
    desk.work_in("left")
    desk.name_room_1()
    x, y = desk.chip(1)

    desk.press_button((x + 60, y), 1)

    field = desk.display.layout.editing.room.name_field
    assert field is not None
    assert (field.outcome, field.text) == ("editing", "Deploys")
    assert desk.typed("left") == b""
