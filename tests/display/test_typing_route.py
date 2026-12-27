"""The key table: which keys go to the input owner, on each operating system."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest
from imgui_bundle import ImVec2, imgui

from punt_lux.display.keys.app_focus import AppFocus
from punt_lux.display.keys.chord import Chord
from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.typing_route import TypingRoute
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

if TYPE_CHECKING:
    from collections.abc import Iterator

_K = imgui.Key


@pytest.fixture
def context() -> Iterator[None]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = ImVec2(800, 600)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    io.config_mac_osx_behaviors = False
    KeyClaims.shared().begin_frame()
    try:
        yield
    finally:
        KeyClaims.shared().begin_frame()
        imgui.destroy_context()


def _hands_over(*keys: imgui.Key) -> bool:
    """Press ``keys`` in order and ask the route on the frame the last arrives."""
    io = imgui.get_io()
    for key in keys:
        io.add_key_event(key, True)
    io.config_input_trickle_event_queue = False
    imgui.new_frame()
    answer = TypingRoute().hands_over(imgui)
    imgui.render()
    return answer


@pytest.mark.parametrize(
    "keys",
    [
        (_K.a,),
        (_K.space,),
        (_K.enter,),
        (_K.keypad_enter,),
        (_K.backspace,),
        (_K.delete,),
        (_K.tab,),
        (_K.escape,),
        (_K.mod_ctrl, _K.d),
        (_K.mod_ctrl, _K.v),
        (_K.mod_ctrl, _K.mod_shift, _K.v),
        (_K.mod_alt, _K.b),
        (_K.mod_ctrl, _K.c),  # nothing is selected, so there is nothing to copy
        (_K.mod_ctrl, _K.a),
    ],
)
def test_a_key_that_types_goes_to_the_input_owner(
    context: None, keys: tuple[imgui.Key, ...]
) -> None:
    assert _hands_over(*keys)


@pytest.mark.parametrize(
    "keys",
    [
        (_K.up_arrow,),
        (_K.page_down,),
        (_K.home,),
        (_K.insert,),
        (_K.f5,),
        (_K.mod_ctrl,),
        (_K.mod_ctrl, _K.insert),
        (_K.mod_super, _K.l),
    ],
)
def test_a_key_the_clicked_frame_keeps(
    context: None, keys: tuple[imgui.Key, ...]
) -> None:
    assert not _hands_over(*keys)


@pytest.mark.parametrize(
    ("keys", "expected"),
    [
        ((_K.mod_super, _K.c), True),  # Cmd with nothing selected to copy
        ((_K.mod_super, _K.a), True),
        ((_K.mod_ctrl, _K.c), True),  # the physical Ctrl: interrupt
        ((_K.mod_super, _K.v), True),
    ],
)
def test_on_macos_cmd_and_ctrl_reach_the_terminal(
    context: None, keys: tuple[imgui.Key, ...], expected: bool
) -> None:
    imgui.get_io().config_mac_osx_behaviors = True

    assert _hands_over(*keys) is expected


def test_a_chord_the_display_claimed_is_not_typing(context: None) -> None:
    KeyClaims.shared().claim(Chord.lux("J"))

    assert not _hands_over(_K.mod_ctrl, _K.mod_shift, _K.j)


def test_nothing_is_handed_over_while_a_button_is_held(context: None) -> None:
    imgui.get_io().add_mouse_button_event(0, True)

    assert not _hands_over(_K.a)


@pytest.mark.parametrize(("panel_held", "reached"), [(False, True), (True, False)])
def test_typing_reaches_no_frame_while_a_panel_has_the_keys(
    context: None, *, panel_held: bool, reached: bool
) -> None:
    owner = HubScopedKey(HubId.stub(), "term")
    imgui.new_frame()

    reach = TypingRoute().reach(imgui, owner, panel_held=panel_held)

    assert (reach.owner == owner) is reached
    imgui.render()


def test_an_inactive_window_is_reported_with_no_input_owner(
    context: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(AppFocus, "is_active", Mock(return_value=False))
    imgui.new_frame()

    reach = TypingRoute().reach(imgui, None, panel_held=False)

    assert not reach.is_app_active
    imgui.render()
