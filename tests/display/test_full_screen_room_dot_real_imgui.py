"""In full screen the current Room's number carries the dot for a hidden window."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from punt_lux.display.tiling.tile_action import TileAction
from tests.display.real_imgui_popups import RealImguiPopups

_TEXT: dict[str, object] = {"kind": "text", "id": "t", "content": "x"}


@pytest.fixture
def ui(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    """A display with one window in full screen."""
    display = RealImguiPopups(monkeypatch)
    display.show_wire("a", _TEXT)
    display.frames(4)
    display.layout.apply(TileAction.TOGGLE_FULLSCREEN)
    display.frames(3)
    yield display
    display.destroy()


def _dotted(ui: RealImguiPopups) -> list[int]:
    return [e.number for e in ui.layout.room_entries() if e.is_marked]


@pytest.mark.parametrize("worth_a_look", [True, False], ids=["asking", "not-asking"])
def test_a_window_arriving_behind_full_screen_dots_the_current_room(
    ui: RealImguiPopups, worth_a_look: bool
) -> None:
    ui.show_wire("b", {**_TEXT, "id": "u"}, worth_a_look=worth_a_look)
    ui.frames(6)

    assert _dotted(ui) == [1]


def test_a_hidden_window_that_asks_for_a_look_dots_the_current_room(
    ui: RealImguiPopups,
) -> None:
    ui.layout.apply(TileAction.TOGGLE_FULLSCREEN)
    ui.show_wire("b", {**_TEXT, "id": "u"})
    ui.frames(6)
    ui.click_in("b", dx=60, dy=60)
    ui.layout.apply(TileAction.TOGGLE_FULLSCREEN)
    ui.frames(3)
    assert _dotted(ui) == []

    ui.show_wire("a", _TEXT, worth_a_look=True)
    ui.frames(6)

    assert _dotted(ui) == [1]


def test_leaving_full_screen_moves_the_dot_to_the_window(ui: RealImguiPopups) -> None:
    ui.show_wire("b", {**_TEXT, "id": "u"})
    ui.frames(6)

    ui.layout.apply(TileAction.TOGGLE_FULLSCREEN)
    ui.frames(3)

    assert _dotted(ui) == []
    assert ui.layout.is_unlooked(ui.key("b"))


def test_with_tiling_off_the_window_is_in_sight_and_the_room_has_no_dot(
    ui: RealImguiPopups,
) -> None:
    ui.show_wire("b", {**_TEXT, "id": "u"})
    ui.frames(6)

    ui.untile()
    ui.frames(3)

    assert _dotted(ui) == []
