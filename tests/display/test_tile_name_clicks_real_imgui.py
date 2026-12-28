"""A tile's name is its tile's over its whole height, with a World menu there."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest
from imgui_bundle import imgui

from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.terminal.painter import Painter
from punt_lux.display.terminal.remote import RemoteSession
from punt_lux.display.terminal.remote_sessions import RemoteSessions
from punt_lux.display.theme.tile_name import TileName
from tests.display.real_imgui_popups import RealImguiPopups
from tests.display.test_room_naming_real_imgui import press
from tests.display.test_terminal_rename_real_imgui import FRAME, FRAME_KEY, HUB, Rig

if TYPE_CHECKING:
    from collections.abc import Iterator

_ABOVE = -5.0  # above the tile's top edge: outside its window


@pytest.fixture
def desk(monkeypatch: pytest.MonkeyPatch) -> Iterator[Rig]:
    """Two tiles over a desktop; the terminal of the rig is not selected."""
    monkeypatch.setattr(Painter, "paint", Mock())
    session = RemoteSession("s1", lambda _frame: None, host="okinos")

    def get(_name: str) -> RemoteSession:
        return session

    monkeypatch.setattr(RemoteSessions, "get", get)
    display = RealImguiPopups(monkeypatch)
    display.on_desktop()
    display.show_wire(
        FRAME,
        {"kind": "terminal", "id": "shell", "session": "s1"},
        title="Terminal 1",
        hub=HUB,
    )
    display.frames(8)
    rig = Rig(display, Mock())
    rig.show_terminal("terminal-s2")
    assert display.layout.selected != FRAME_KEY
    yield rig
    KeyClaims.shared().begin_frame()
    session.close()
    display.destroy()


def _menu_open(rig: Rig) -> bool:
    return rig.display._server._menus.world_menu_open


@pytest.mark.parametrize("dy", [_ABOVE, 5.0])
def test_a_click_on_a_name_selects_its_tile_and_opens_no_menu(
    desk: Rig, dy: float
) -> None:
    desk.mouse(TileName.inset() + 4, dy, clicks=1)

    assert (desk.display.layout.selected, _menu_open(desk)) == (FRAME_KEY, False)


def test_a_double_click_above_the_edge_opens_the_field_and_no_menu(desk: Rig) -> None:
    desk.mouse(TileName.inset() + 4, _ABOVE, clicks=2)

    assert (desk.is_naming, _menu_open(desk)) == (True, False)


def test_a_click_beside_the_name_still_opens_the_menu(desk: Rig) -> None:
    text = imgui.calc_text_size("Terminals :: Terminal 1").x

    desk.mouse(TileName.inset() + text + 60, _ABOVE, clicks=1)

    assert _menu_open(desk)


def test_with_frame_names_off_the_spot_is_desktop(desk: Rig) -> None:
    press(desk.display, imgui.Key.n, chord=True)
    desk.display.frames(4)

    desk.mouse(TileName.inset() + 4, _ABOVE, clicks=1)

    assert _menu_open(desk)


def test_any_tile_with_a_name_takes_the_click(desk: Rig) -> None:
    desk.display.show_text("notes")
    desk.display.frames(8)
    desk.display.layout.raised(FRAME_KEY)
    desk.display.frames(4)
    window = desk.display.frame_window("notes")
    io = imgui.get_io()
    io.add_mouse_pos_event(window.pos.x + TileName.inset() + 4, window.pos.y + _ABOVE)
    desk.display.frames(2)
    for down in (True, False):
        io.add_mouse_button_event(0, down)
        desk.display.frames(1)
    desk.display.frames(4)

    selected = desk.display.layout.selected
    assert selected is not None
    assert (selected.local, _menu_open(desk)) == ("notes", False)


def test_a_click_above_the_edge_leaves_the_tile_holding_the_keys(desk: Rig) -> None:
    desk.mouse(TileName.inset() + 4, _ABOVE, clicks=1)

    name = desk.display.focused_window_name()
    assert name == desk.display.frame_window(FRAME).name
