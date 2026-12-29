"""The selected frame keeps the keyboard in whatever order frames come back."""

from __future__ import annotations

from itertools import permutations
from typing import TYPE_CHECKING, Literal

import pytest

from punt_lux.display.display_log import DisplayLog
from punt_lux.display.settings.rooms_file import RoomsFile
from punt_lux.display.tiling.tile_action import TileAction
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Sequence
    from pathlib import Path

type Arrangement = Literal["tiled", "floated", "untiled"]

_FRAMES = ("fa", "fb", "fc")
_ORDERS = tuple(permutations(_FRAMES))


@pytest.fixture
def start(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Iterator[Callable[[], RealImguiPopups]]:
    """Start a Display over one layout file, stopping the one before it."""
    running: list[RealImguiPopups] = []

    def start_display() -> RealImguiPopups:
        if running:
            stopped = running.pop()
            stopped.layout.save()
            stopped.destroy()
        display = RealImguiPopups(monkeypatch)
        running.append(display)
        file = RoomsFile(tmp_path / "rooms.json")
        display.layout.keep(DisplayLog().record_error, file)
        return display

    yield start_display
    for display in running:
        display.destroy()


def _show(display: RealImguiPopups, frames: Sequence[str]) -> None:
    for frame in frames:
        display.show_input(frame)
        display.frames(3)
    display.frames(3)


def _select(display: RealImguiPopups, frame: str, arrangement: Arrangement) -> None:
    """Show every frame as ``arrangement`` has it, then click ``frame``."""
    _show(display, _FRAMES)
    display.layout.raised(display.key(_FRAMES[-1]))
    display.frames(3)
    if arrangement == "untiled":
        display.untile()
    elif arrangement == "floated":
        display.layout.apply(TileAction.TOGGLE_FLOAT)
    display.frames(3)
    if arrangement == "tiled":
        display.click_in(frame, dx=60, dy=60)
    else:
        display.layout.raised(display.key(frame))
        display.frames(5)


def _keyboard_is_on(display: RealImguiPopups, frame: str) -> bool:
    assert display.layout.selected == display.key(frame)
    return display.focused_window_name().endswith(f"\x1f{frame}")


@pytest.mark.parametrize("arrangement", ["tiled", "floated", "untiled"])
@pytest.mark.parametrize("order", _ORDERS, ids="-".join)
@pytest.mark.parametrize("selected", ["fa", "fc"])
def test_the_selected_frame_has_the_keyboard_after_a_display_restart(
    start: Callable[[], RealImguiPopups],
    selected: str,
    order: tuple[str, ...],
    arrangement: Arrangement,
) -> None:
    _select(start(), selected, arrangement)

    restarted = start()
    _show(restarted, order)

    assert _keyboard_is_on(restarted, selected)


@pytest.mark.parametrize("arrangement", ["tiled", "floated", "untiled"])
@pytest.mark.parametrize("order", _ORDERS, ids="-".join)
def test_the_selected_frame_has_the_keyboard_after_a_hub_restart(
    start: Callable[[], RealImguiPopups],
    order: tuple[str, ...],
    arrangement: Arrangement,
) -> None:
    display = start()
    _select(display, "fa", arrangement)
    for frame in _FRAMES:
        display.dispose_frame(frame)
    display.frames(3)

    _show(display, order)

    assert _keyboard_is_on(display, "fa")


@pytest.mark.parametrize("arrangement", ["tiled", "floated", "untiled"])
def test_one_lost_frame_returning_leaves_the_keyboard_where_it_was(
    start: Callable[[], RealImguiPopups], arrangement: Arrangement
) -> None:
    display = start()
    _select(display, "fa", arrangement)
    display.dispose_frame("fb")
    display.frames(3)

    _show(display, ("fb",))

    assert _keyboard_is_on(display, "fa")


def test_a_click_while_frames_are_still_returning_keeps_the_keyboard(
    start: Callable[[], RealImguiPopups],
) -> None:
    _select(start(), "fa", "tiled")
    restarted = start()
    _show(restarted, ("fb",))
    restarted.click_in("fb", dx=60, dy=60)

    _show(restarted, ("fc", "fa"))

    assert _keyboard_is_on(restarted, "fb")


def test_a_new_frame_leaves_the_selection_and_the_keyboard_where_they_were(
    start: Callable[[], RealImguiPopups],
) -> None:
    _select(start(), "fa", "tiled")
    restarted = start()
    _show(restarted, _FRAMES)

    _show(restarted, ("fd",))

    assert _keyboard_is_on(restarted, "fa")


def test_a_returned_floating_frame_paints_above_the_tiles(
    start: Callable[[], RealImguiPopups],
) -> None:
    _select(start(), "fc", "floated")
    restarted = start()

    _show(restarted, ("fc", "fa", "fb"))

    order = [
        window.name.rsplit("\x1f", 1)[-1]
        for window in restarted.windows_back_to_front()
        if window.name.rsplit("\x1f", 1)[-1] in _FRAMES
    ]
    assert order[-1] == "fc"


def test_leaving_full_screen_leaves_the_keyboard_with_the_selected_frame(
    start: Callable[[], RealImguiPopups],
) -> None:
    display = start()
    _select(display, "fa", "tiled")
    display.layout.apply(TileAction.TOGGLE_FULLSCREEN)
    display.frames(4)

    display.layout.apply(TileAction.TOGGLE_FULLSCREEN)
    display.frames(4)

    assert _keyboard_is_on(display, "fa")
