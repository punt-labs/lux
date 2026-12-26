"""Naming a Room on a real ImGui display: keys, mouse, focus and terminals."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.live_context import LiveContext
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    shown = RealImguiPopups(monkeypatch)
    shown.show_input("logs")
    shown.frames(6)
    yield shown
    KeyClaims.shared().begin_frame()
    shown.destroy()


def press(display: RealImguiPopups, key: imgui.Key, *, chord: bool = False) -> None:
    """Press and release ``key``, with the Lux modifiers when ``chord``."""
    io = imgui.get_io()
    mods = [imgui.Key.mod_ctrl]
    if not io.config_mac_osx_behaviors:
        mods.append(imgui.Key.mod_shift)
    keys = [*mods, key] if chord else [key]
    for each in keys:
        io.add_key_event(each, True)
    display.frames(2)
    for each in reversed(keys):
        io.add_key_event(each, False)
    display.frames(4)


def open_field(display: RealImguiPopups) -> None:
    press(display, imgui.Key.period, chord=True)


def type_text(display: RealImguiPopups, text: str) -> None:
    for letter in text:
        imgui.get_io().add_input_character(ord(letter))
        display.frames(1)
    display.frames(2)


def room_name(display: RealImguiPopups) -> str:
    return display.layout._layout.rooms.current.name


def is_naming(display: RealImguiPopups) -> bool:
    return display.layout.editing.room.is_naming


def test_return_keeps_the_typed_name(display: RealImguiPopups) -> None:
    open_field(display)
    type_text(display, "Deploys")

    press(display, imgui.Key.enter)

    assert (room_name(display), is_naming(display)) == ("Deploys", False)


def test_escape_leaves_the_name_as_it_was(display: RealImguiPopups) -> None:
    open_field(display)
    type_text(display, "Deploys")
    press(display, imgui.Key.enter)
    open_field(display)
    type_text(display, "Other")

    press(display, imgui.Key.escape)

    assert (room_name(display), is_naming(display)) == ("Deploys", False)


def test_an_empty_field_kept_removes_the_name(display: RealImguiPopups) -> None:
    open_field(display)
    type_text(display, "Deploys")
    press(display, imgui.Key.enter)
    open_field(display)
    press(display, imgui.Key.backspace)

    press(display, imgui.Key.enter)

    assert room_name(display) == ""


def test_the_field_holds_no_more_than_the_limit(display: RealImguiPopups) -> None:
    open_field(display)

    type_text(display, "abcdefghijklmnopqrstuvwxyz0123")

    field = display.layout.editing.room.name_field
    assert field is not None
    assert field.text == "abcdefghijklmnopqrstuvwx"


def test_a_click_elsewhere_cancels(display: RealImguiPopups) -> None:
    open_field(display)
    type_text(display, "Deploys")

    display.click_in("logs", dx=200, dy=150)

    assert (room_name(display), is_naming(display)) == ("", False)


def test_typing_goes_to_the_field_and_no_frame_holds_focus(
    display: RealImguiPopups,
) -> None:
    before = display.focused_window_name()

    open_field(display)

    assert before.endswith("\x1flogs")
    assert not display.focused_window_name().endswith("\x1flogs")
    assert KeyClaims.shared().any_claimed


@pytest.mark.parametrize("closing", [imgui.Key.enter, imgui.Key.escape])
def test_the_frame_takes_the_keys_back_after_the_field(
    display: RealImguiPopups, closing: imgui.Key
) -> None:
    open_field(display)

    press(display, closing)

    assert display.focused_window_name().endswith("\x1flogs")
    assert not KeyClaims.shared().any_claimed


def test_a_double_click_on_a_chip_opens_the_field(display: RealImguiPopups) -> None:
    bar = next(w for w in LiveContext().windows if "dock_bar" in w.name)
    io = imgui.get_io()
    io.add_mouse_pos_event(bar.pos.x + 20, bar.pos.y + bar.size.y / 2)
    display.frames(2)

    for down in (True, False, True, False):
        io.add_mouse_button_event(0, down)
        display.frames(1)
    display.frames(3)

    assert is_naming(display)
