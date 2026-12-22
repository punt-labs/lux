"""A frame that floats by default returns from a tile at the size it had floating."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from punt_lux.display.tiling.tile_action import TileAction

if TYPE_CHECKING:
    from collections.abc import Iterator

    from tests.display.real_imgui_popups import RealImguiPopups

from tests.display.real_imgui_popups import RealImguiPopups as _Display


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Display]:
    popups = _Display(monkeypatch)
    yield popups
    popups.destroy()


def _show_player(display: RealImguiPopups) -> None:
    """Show a small floating-by-default frame: a few lines and a short table."""
    lines = [
        {"kind": "text", "id": f"line-{i}", "content": f"Now playing {i}"}
        for i in range(3)
    ]
    table = {
        "kind": "table",
        "id": "albums",
        "columns": ["Album", "Genre", "Tracks"],
        "rows": [[f"Album {i}", "Jazz", str(8 + i)] for i in range(6)],
    }
    display.show_wire("player", *lines, table, flags={"floating": True})
    display.frames(8)


def _size(display: RealImguiPopups) -> tuple[float, float]:
    window = display.frame_window("player")
    return round(window.size.x), round(window.size.y)


def _tile_then_float(display: RealImguiPopups) -> None:
    display.layout.apply(TileAction.TOGGLE_FLOAT)
    display.frames(8)
    display.layout.apply(TileAction.TOGGLE_FLOAT)
    display.frames(8)


def test_a_content_sized_float_returns_from_a_tile_at_its_content_size(
    display: RealImguiPopups,
) -> None:
    _show_player(display)
    before = _size(display)

    _tile_then_float(display)

    assert _size(display) == before


def test_a_float_the_user_resized_keeps_that_size_across_tile_and_float(
    display: RealImguiPopups,
) -> None:
    _show_player(display)
    window = display.frame_window("player")
    grip = (window.pos.x + window.size.x - 4, window.pos.y + window.size.y - 4)
    io = imgui.get_io()
    io.add_mouse_pos_event(*grip)
    display.frames(2)
    io.add_mouse_button_event(0, True)
    display.frames(2)
    io.add_mouse_pos_event(grip[0] + 120, grip[1] + 90)
    display.frames(3)
    io.add_mouse_button_event(0, False)
    display.frames(3)
    resized = _size(display)

    _tile_then_float(display)

    assert _size(display) == resized


def test_no_frame_window_takes_part_in_docking_while_tiling_is_on(
    display: RealImguiPopups,
) -> None:
    _show_player(display)
    display.show_text("tile")
    display.frames(8)
    no_docking = imgui.WindowFlags_.no_docking.value

    assert [
        display.frame_window("player").flags & no_docking,
        display.frame_window("tile").flags & no_docking,
    ] == [no_docking, no_docking]


def test_frame_windows_dock_again_when_tiling_is_off(
    display: RealImguiPopups,
) -> None:
    _show_player(display)
    display.layout.set_tiling(on=False)
    display.frames(8)

    assert (
        not display.frame_window("player").flags & imgui.WindowFlags_.no_docking.value
    )
