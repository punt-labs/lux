"""Renaming a terminal in place on a real ImGui display."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest
from imgui_bundle import imgui

from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.replica.address_rendering import AddressRendering
from punt_lux.display.terminal.painter import Painter
from punt_lux.display.terminal.remote import RemoteSession
from punt_lux.display.terminal.remote_sessions import RemoteSessions
from punt_lux.display.terminal_name_box import TerminalNameBox
from punt_lux.display.theme.tile_name import TileName
from punt_lux.display.tiling.tile_action import NameRoom, RenameTerminal, TileAction
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.kernel.local_host import LocalHost
from punt_lux.pty.terminal_scenes import TerminalScenes
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.stream.rename_request import Renamed, RenameRefused
from tests.display.real_imgui_popups import RealImguiPopups
from tests.display.test_room_naming_real_imgui import press, type_text

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from punt_lux.display.replica import Frame
    from punt_lux.wire.stream.rename_request import RenameAnswer

HUB = HubId(LocalHost.name().lower(), 4242)
# The Hub keys a frame by the connection that owns it and the sender's own id.
FRAME = ConnectionScopedId.compose(
    ConnectionId("93d7b8575baa3c5d"), TerminalScenes().scene_id("s1")
)


FRAME_KEY = HubScopedKey(HUB, FRAME)


class Daemon:
    """Stands where luxd-pty stands: records each rename and answers on demand."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, str]] = []
        self.hubs: list[HubId] = []
        self._answers: list[Callable[[RenameAnswer], None]] = []

    def rename(
        self,
        terminal: HubScopedKey,
        label: str,
        answer: Callable[[RenameAnswer], None],
    ) -> None:
        self.asked.append((terminal.local, label))
        self.hubs.append(terminal.hub)
        self._answers.append(answer)

    def answer(self, reply: RenameAnswer) -> None:
        self._answers.pop(0)(reply)


class Rig:
    """One display showing one terminal the local daemon opened."""

    def __init__(self, display: RealImguiPopups, daemon: Daemon) -> None:
        self.display = display
        self.daemon = daemon

    def rename_key(self) -> None:
        press(self.display, imgui.Key.comma, chord=True)

    @property
    def title(self) -> str:
        frame = self.display._server._scenes.frame(FRAME, HUB)
        assert frame is not None
        return frame.heading.title

    @property
    def is_naming(self) -> bool:
        return self.display.layout.editing.is_naming

    @property
    def refusal(self) -> str:
        edit = self.display.layout.editing.terminal.edit
        return "" if edit is None else edit.refusal

    def show_terminal(self, window: str, *, hub: HubId = HUB) -> str:
        """Push a terminal frame the sender calls ``window`` and return its id."""
        frame = ConnectionScopedId.compose(ConnectionId("93d7b8575baa3c5d"), window)
        spec = {"kind": "terminal", "id": "shell", "session": "s2"}
        self.display.show_wire(frame, spec, title="Terminal 2", hub=hub)
        self.display.frames(8)
        return frame

    def mouse(self, dx: float, dy: float, *, clicks: int) -> None:
        """Click ``clicks`` times at an offset from the terminal frame's corner."""
        window = self.display.frame_window(FRAME)
        io = imgui.get_io()
        io.add_mouse_pos_event(window.pos.x + dx, window.pos.y + dy)
        self.display.frames(2)
        for _ in range(clicks):
            for down in (True, False):
                io.add_mouse_button_event(0, down)
                self.display.frames(1)
        self.display.frames(4)


@pytest.fixture
def rig(monkeypatch: pytest.MonkeyPatch) -> Iterator[Rig]:
    monkeypatch.setattr(Painter, "paint", Mock())
    daemon = Daemon()
    session = RemoteSession("s1", lambda _frame: None, host="okinos")

    def get(_name: str) -> RemoteSession:
        return session

    monkeypatch.setattr(RemoteSessions, "get", get)
    monkeypatch.setattr(RemoteSessions, "rename", daemon.rename, raising=False)
    display = RealImguiPopups(monkeypatch)
    display.show_wire(
        FRAME,
        {"kind": "terminal", "id": "shell", "session": "s1"},
        title="Terminal 1",
        hub=HUB,
    )
    display.frames(8)
    yield Rig(display, daemon)
    KeyClaims.shared().begin_frame()
    session.close()
    display.destroy()


def test_return_sends_the_name_and_the_new_one_shows(rig: Rig) -> None:
    rig.rename_key()
    type_text(rig.display, "Deploys")
    press(rig.display, imgui.Key.enter)
    assert (rig.daemon.asked, rig.daemon.hubs) == ([("s1", "Deploys")], [HUB])

    rig.daemon.answer(Renamed("Deploys"))
    rig.display.frames(4)

    assert (rig.title, rig.is_naming) == ("Deploys", False)


def test_escape_cancels_and_asks_nothing(rig: Rig) -> None:
    rig.rename_key()
    type_text(rig.display, "Deploys")

    press(rig.display, imgui.Key.escape)

    assert (rig.is_naming, rig.daemon.asked) == (False, [])


def test_return_on_the_unchanged_name_asks_nothing(rig: Rig) -> None:
    rig.rename_key()

    press(rig.display, imgui.Key.enter)

    assert (rig.is_naming, rig.daemon.asked) == (False, [])


def test_an_emptied_name_is_sent_so_the_program_names_it(rig: Rig) -> None:
    rig.rename_key()
    press(rig.display, imgui.Key.delete)

    press(rig.display, imgui.Key.enter)

    assert rig.daemon.asked == [("s1", "")]


def test_a_click_elsewhere_cancels(rig: Rig) -> None:
    rig.rename_key()
    type_text(rig.display, "Deploys")

    rig.mouse(150, 150, clicks=1)

    assert (rig.is_naming, rig.daemon.asked) == (False, [])


@pytest.mark.parametrize("key", [imgui.Key.left_arrow, imgui.Key._2])
def test_moving_the_selection_or_the_room_cancels(rig: Rig, key: imgui.Key) -> None:
    rig.show_terminal("terminal-s2")
    rig.rename_key()

    press(rig.display, key, chord=True)

    assert (rig.is_naming, rig.daemon.asked) == (False, [])


def test_the_field_goes_with_its_terminal(rig: Rig) -> None:
    rig.rename_key()

    rig.display.remove_scene(FRAME, HUB)
    rig.display.frames(4)

    assert not rig.is_naming


def test_a_refusal_keeps_the_field_and_says_why(rig: Rig) -> None:
    rig.rename_key()
    type_text(rig.display, "Deploys")
    press(rig.display, imgui.Key.enter)

    rig.daemon.answer(RenameRefused("already in use", retryable=False))
    rig.display.frames(4)

    assert (rig.is_naming, rig.refusal) == (True, "already in use")
    press(rig.display, imgui.Key.enter)
    assert rig.daemon.asked == [("s1", "Deploys")] * 2


def test_a_second_return_waits_for_the_answer(rig: Rig) -> None:
    rig.rename_key()
    type_text(rig.display, "Deploys")

    press(rig.display, imgui.Key.enter)
    press(rig.display, imgui.Key.enter)

    assert (rig.is_naming, rig.daemon.asked) == (True, [("s1", "Deploys")])


def test_the_field_holds_the_keyboard(rig: Rig) -> None:
    rig.rename_key()

    assert KeyClaims.shared().any_claimed
    assert not rig.display.focused_window_name().endswith(FRAME)


@pytest.mark.parametrize(
    ("window", "hub"),
    [
        ("notes", HUB),
        ("terminal-s2", HubId("elsewhere.example.com", 4242)),
    ],
)
def test_the_key_passes_over_a_frame_the_local_daemon_does_not_own(
    rig: Rig, window: str, hub: HubId
) -> None:
    rig.display.remove_scene(FRAME, HUB)
    rig.show_terminal(window, hub=hub)

    rig.rename_key()

    assert not rig.is_naming


def test_a_double_click_on_the_name_opens_the_field(rig: Rig) -> None:
    rig.mouse(TileName.inset() + 4, 1, clicks=2)

    assert rig.is_naming


def test_a_double_click_elsewhere_in_the_tile_does_not(rig: Rig) -> None:
    rig.mouse(150, 150, clicks=2)

    assert not rig.is_naming


def test_a_program_retitling_under_the_open_field_keeps_the_owner(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    heads: list[str] = []

    def owned(_addressing: AddressRendering, frame: Frame) -> str:
        return f"Terminals :: {frame.heading.title}"

    def record(_box: TerminalNameBox, head: str, *_rest: object) -> None:
        heads.append(head)

    monkeypatch.setattr(AddressRendering, "frame_title", owned)
    monkeypatch.setattr(TerminalNameBox, "_head", record)
    rig.rename_key()
    before = heads[-1]
    heads.clear()

    rig.display.show_wire(
        FRAME,
        {"kind": "terminal", "id": "shell", "session": "s1"},
        title="vim",
        hub=HUB,
    )
    rig.display.frames(4)

    assert heads
    assert heads[-1] == before


def test_escape_closes_a_field_waiting_for_its_answer(rig: Rig) -> None:
    rig.rename_key()
    type_text(rig.display, "Deploys")
    press(rig.display, imgui.Key.enter)

    press(rig.display, imgui.Key.escape)

    assert (rig.is_naming, KeyClaims.shared().any_claimed) == (False, False)


def test_a_click_elsewhere_closes_a_field_waiting_for_its_answer(rig: Rig) -> None:
    rig.rename_key()
    type_text(rig.display, "Deploys")
    press(rig.display, imgui.Key.enter)

    rig.mouse(150, 150, clicks=1)

    assert not rig.is_naming


def test_a_double_click_on_a_floating_title_bar_still_docks(rig: Rig) -> None:
    rig.display.untile()
    rig.display.frames(6)

    rig.mouse(150, 10, clicks=2)

    frame = rig.display._server._scenes.frame(FRAME, HUB)
    assert frame is not None
    assert frame.is_docked


@pytest.mark.parametrize("dy", [-5, -2, 2, 5])
def test_a_double_click_on_an_unselected_tiles_name_selects_it_and_opens(
    rig: Rig, dy: int
) -> None:
    rig.show_terminal("terminal-s2")  # an arrival takes the selection
    assert rig.display.layout.selected != FRAME_KEY

    rig.mouse(TileName.inset() + 4, dy, clicks=2)

    assert (rig.display.layout.selected, rig.is_naming) == (FRAME_KEY, True)


@pytest.mark.parametrize("scale", [1.0, 2.0])
def test_the_box_of_a_full_screen_name_stays_below_the_menu_bar(
    rig: Rig, scale: float
) -> None:
    rig.display.font_scale(scale)
    rig.display.layout.apply(TileAction.TOGGLE_FULLSCREEN)
    rig.display.frames(8)

    rig.rename_key()

    box = imgui.internal.find_window_by_name("##terminal_name")
    assert box is not None
    assert box.pos.y >= imgui.get_main_viewport().work_pos.y


def test_a_narrow_tile_shrinks_the_field_before_it_cuts_the_owner(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    heads: list[str] = []

    def owned(_addressing: AddressRendering, frame: Frame) -> str:
        return f"Terminals :: {frame.heading.title}"

    def record(_box: TerminalNameBox, head: str, *_rest: object) -> None:
        heads.append(head)

    monkeypatch.setattr(AddressRendering, "frame_title", owned)
    monkeypatch.setattr(TerminalNameBox, "_head", record)
    imgui.get_io().display_size = imgui.ImVec2(320.0, 600.0)
    rig.display.frames(8)

    rig.rename_key()
    rig.display.frames(2)

    assert heads[-1] == "Terminals :: "


@pytest.mark.parametrize(
    "action", [TileAction.TOGGLE_FLOAT, TileAction.TOGGLE_FULLSCREEN]
)
def test_a_float_and_a_nameless_full_screen_rename_too(
    rig: Rig, action: TileAction
) -> None:
    rig.display.layout.apply(action)
    if action is TileAction.TOGGLE_FULLSCREEN:
        press(rig.display, imgui.Key.n, chord=True)  # Frame Names off
        assert not rig.display._server._settings.tile_names_shown
    rig.display.frames(6)

    rig.rename_key()
    type_text(rig.display, "Deploys")
    press(rig.display, imgui.Key.enter)
    rig.daemon.answer(Renamed("Deploys"))
    rig.display.frames(4)

    assert (rig.title, rig.is_naming) == ("Deploys", False)


def test_hovering_another_tile_leaves_the_selection_under_the_field(rig: Rig) -> None:
    other = rig.show_terminal("terminal-s2")
    rig.display.layout.raised(FRAME_KEY)
    rig.display.frames(4)
    rig.rename_key()

    window = rig.display.frame_window(other)
    for dx in (40.0, 60.0):
        imgui.get_io().add_mouse_pos_event(window.pos.x + dx, window.pos.y + 60.0)
        rig.display.frames(3)

    assert (rig.display.layout.selected, rig.is_naming) == (FRAME_KEY, True)


def test_a_frame_arriving_takes_no_focus_from_the_field(rig: Rig) -> None:
    rig.rename_key()
    type_text(rig.display, "Dep")

    rig.show_terminal("terminal-s2")
    type_text(rig.display, "loys")
    press(rig.display, imgui.Key.enter)

    assert rig.daemon.asked == [("s1", "Deploys")]


def test_docking_the_frame_cancels_the_field(rig: Rig) -> None:
    rig.rename_key()
    frame = rig.display._server._scenes.frame(FRAME, HUB)
    assert frame is not None

    frame.minimize()
    rig.display.frames(6)

    assert (frame.is_docked, rig.is_naming) == (True, False)


def test_a_double_click_on_the_border_right_of_the_name_does_nothing(
    rig: Rig,
) -> None:
    text = imgui.calc_text_size("Terminals :: Terminal 1").x

    rig.mouse(TileName.inset() + text + 40, 0, clicks=2)

    assert not rig.is_naming


def test_the_room_field_and_a_terminals_close_each_other(rig: Rig) -> None:
    editing = rig.display.layout.editing
    rig.rename_key()

    rig.display.layout.apply(NameRoom())
    assert (editing.room.is_naming, editing.terminal.is_naming) == (True, False)

    rig.display.layout.apply(RenameTerminal())
    assert (editing.room.is_naming, editing.terminal.is_naming) == (False, True)


def test_a_cleared_launcher_name_shows_what_the_daemon_gives_back(rig: Rig) -> None:
    rig.rename_key()
    press(rig.display, imgui.Key.delete)
    press(rig.display, imgui.Key.enter)

    rig.daemon.answer(Renamed("Monitor"))
    rig.display.frames(4)

    assert (rig.daemon.asked, rig.title) == ([("s1", "")], "Monitor")


def test_the_tile_being_renamed_paints_no_name_under_its_field(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    painted: list[str] = []

    def record(_name: TileName, title: str) -> None:
        painted.append(title)

    monkeypatch.setattr(TileName, "paint", record)
    rig.display.layout.apply(TileAction.TOGGLE_FULLSCREEN)
    rig.rename_key()
    painted.clear()

    rig.display.frames(2)

    assert painted == []
