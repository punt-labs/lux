"""Floating windows keep their front-to-back order, through real ImGui."""

from __future__ import annotations

from itertools import permutations
from typing import TYPE_CHECKING

import pytest

from punt_lux.display.display_log import DisplayLog
from punt_lux.display.handoff import Handoff
from punt_lux.display.settings.rooms_file import RoomsFile
from punt_lux.display.settings.split_positions import SplitPositions
from punt_lux.display.settings.store import SettingsStore
from punt_lux.display.terminal.remote_pools import RemotePools
from punt_lux.display.tiling.tile_action import MoveToRoom, SwitchRoom, TileAction
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Sequence
    from pathlib import Path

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


def _floated(display: RealImguiPopups, frames: Sequence[str] = _FRAMES) -> None:
    """Show ``frames`` and float each, so the last named ends in front."""
    _show(display, frames)
    for frame in frames:
        display.layout.raised(display.key(frame))
        display.frames(3)
        display.layout.apply(TileAction.TOGGLE_FLOAT)
        display.frames(3)


def _choose(display: RealImguiPopups, *frames: str) -> None:
    """Bring each of ``frames`` to the front in turn, as the Windows menu does."""
    for frame in frames:
        display.layout.raised(display.key(frame))
        display.frames(4)


def _order(display: RealImguiPopups, frames: Sequence[str] = _FRAMES) -> list[str]:
    """Return ``frames``' windows back to front, as they are painted."""
    named = (w.name.rsplit("\x1f", 1)[-1] for w in display.windows_back_to_front())
    return [name for name in named if name in frames]


@pytest.mark.parametrize("returning", _ORDERS, ids="-".join)
@pytest.mark.parametrize("left", _ORDERS, ids="-".join)
def test_floats_come_back_in_the_order_they_had(
    start: Callable[[], RealImguiPopups],
    left: tuple[str, ...],
    returning: tuple[str, ...],
) -> None:
    display = start()
    _floated(display)
    _choose(display, *left)
    assert _order(display) == list(left)

    restarted = start()
    _show(restarted, returning)

    assert _order(restarted) == list(left)
    assert restarted.layout.selected == restarted.key(left[-1])
    assert restarted.focused_window_name().endswith(f"\x1f{left[-1]}")


def test_a_late_window_takes_its_level_below_the_one_that_was_in_front(
    start: Callable[[], RealImguiPopups],
) -> None:
    display = start()
    _floated(display)
    restarted = start()
    _show(restarted, ("fc", "fa"))

    _show(restarted, ("fb",))

    assert _order(restarted) == ["fa", "fb", "fc"]


def test_a_returned_window_stays_below_one_clicked_while_it_was_away(
    start: Callable[[], RealImguiPopups],
) -> None:
    display = start()
    _floated(display)  # fc in front
    restarted = start()
    _show(restarted, ("fa", "fb"))
    restarted.click_in("fb", dx=60, dy=10)  # already the front one here

    _show(restarted, ("fc",))

    assert _order(restarted) == ["fa", "fc", "fb"]


def test_a_new_window_goes_in_front_and_stays_there(
    start: Callable[[], RealImguiPopups],
) -> None:
    display = start()
    _floated(display)
    restarted = start()
    _show(restarted, ("fa",))
    _floated(restarted, ("fd",))

    _show(restarted, ("fb", "fc"))

    assert _order(restarted, (*_FRAMES, "fd"))[-1] == "fd"


def test_a_lost_window_returns_to_its_level(
    start: Callable[[], RealImguiPopups],
) -> None:
    display = start()
    _floated(display)
    display.dispose_frame("fa")
    display.frames(3)
    restarted = start()  # the level is kept with no window to show for it
    _show(restarted, ("fb", "fc"))

    _show(restarted, ("fa",))

    assert _order(restarted) == ["fa", "fb", "fc"]


def test_windows_in_a_room_off_screen_keep_their_order(
    start: Callable[[], RealImguiPopups],
) -> None:
    display = start()
    _floated(display)
    _choose(display, "fc", "fa", "fb")
    display.layout.apply(SwitchRoom(2))
    display.frames(4)

    restarted = start()
    _show(restarted, ("fb", "fc", "fa"))
    restarted.layout.apply(SwitchRoom(1))
    restarted.frames(5)

    assert _order(restarted) == ["fc", "fa", "fb"]


def test_offscreen_capture_follows_the_visible_stack_without_restacking_it(
    start: Callable[[], RealImguiPopups],
) -> None:
    display = start()
    _floated(display)
    tiles = display.layout
    projection = tiles.room_projection(
        RemotePools(Handoff.detached()), SplitPositions(SettingsStore())
    )
    blue = tiles._layout.rooms.current
    _choose(display, "fc", "fa", "fb")
    expected = _order(display)
    assert expected == ["fc", "fa", "fb"]
    tiles.apply(SwitchRoom(2))
    _floated(display, ("other",))
    before = tiles._stack.order
    assert [frame.frame_id for frame, _ in projection._windows(blue)] == expected
    assert tiles._stack.order == before
    assert tiles.current_room == 2 and tiles.selected == display.key("other")
    tiles.apply(SwitchRoom(1))
    display.frames(4)
    assert _order(display) == expected


def test_a_window_moved_to_another_room_lands_behind_the_selected_one(
    start: Callable[[], RealImguiPopups],
) -> None:
    display = start()
    _floated(display, ("fa",))
    display.layout.apply(SwitchRoom(2))
    display.frames(4)
    _floated(display, ("fb", "fc"))
    display.layout.apply(SwitchRoom(1))
    display.frames(4)
    _choose(display, "fa")  # used since fb and fc were
    display.layout.apply(MoveToRoom(2))
    display.frames(4)

    display.layout.apply(SwitchRoom(2))
    display.frames(5)

    assert _order(display) == ["fb", "fa", "fc"]
    assert display.layout.selected == display.key("fc")


def test_a_window_cleared_and_shown_again_at_once_keeps_a_level(
    start: Callable[[], RealImguiPopups],
) -> None:
    display = start()
    display.untile()
    _show(display, _FRAMES)
    _choose(display, *_FRAMES)
    display.remove_scene("fa")
    display.show_input("fa")  # before the next paint, so ImGui never lost it
    display.frames(4)
    shown = _order(display)

    restarted = start()
    restarted.untile()
    _show(restarted, ("fb", "fc", "fa"))

    assert _order(restarted) == shown


def test_undocking_every_window_leaves_the_selected_one_in_front(
    start: Callable[[], RealImguiPopups],
) -> None:
    display = start()
    _floated(display)
    _choose(display, "fa")
    docked = [display.replica_frame(display.key(frame)) for frame in _FRAMES]
    for frame in docked:
        frame.minimize()
    display.frames(4)
    for frame in docked:
        frame.restore()
    display.frames(4)

    assert display.key(_order(display)[-1]) == display.layout.selected
