"""The mouse wheel over the Room chips steps through the Rooms, stopping at the ends."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from imgui_bundle import ImVec2

from punt_lux.display.room_chips import RoomChips
from punt_lux.display.room_strip import RoomStrip
from punt_lux.display.room_wheel import RoomWheel
from punt_lux.display.tiling.room import RoomEntry
from punt_lux.display.tiling.tile_action import SwitchRoom

# Chips are 20 wide with 4 between them, from (10, 675): four end at x = 102.
_ON_STRIP = (32.0, 685.0)  # in the gap after the first chip
_PAST_STRIP = (110.0, 685.0)
_DOWN, _UP = -1.0, 1.0


def _text_size(text: str) -> ImVec2:
    return ImVec2(7.0 * len(text), 13.0)


class _Strip:
    """A strip of chips, one wheel, and the Room on screen."""

    def __init__(self, current: int, count: int = 4) -> None:
        self.current = current
        self.count = count
        self.wheel = RoomWheel()

    def scroll(
        self,
        delta: float,
        at: tuple[float, float] = _ON_STRIP,
        *,
        hovered: bool = True,
    ) -> int:
        """Turn the wheel once with the pointer ``at``; return the Room after it."""
        imgui = SimpleNamespace(
            get_mouse_pos=lambda: ImVec2(*at),
            get_io=lambda: SimpleNamespace(mouse_wheel=delta),
            calc_text_size=_text_size,
        )
        rooms = tuple(
            RoomEntry(n, n == self.current, False) for n in range(1, self.count + 1)
        )
        chips = RoomChips(imgui, rooms, (10.0, 800.0), is_naming=False)
        strip = RoomStrip(imgui, chips, ImVec2(10.0, 675.0), None)
        for action in strip.scrolled(self.wheel, hovered=hovered):
            assert isinstance(action, SwitchRoom)
            self.current = action.number
        return self.current


def test_wheel_down_goes_to_the_next_room() -> None:
    assert _Strip(2).scroll(_DOWN) == 3


def test_wheel_up_goes_to_the_previous_room() -> None:
    assert _Strip(2).scroll(_UP) == 1


@pytest.mark.parametrize(("start", "delta"), [(4, _DOWN), (1, _UP)])
def test_wheel_stops_at_each_end(start: int, delta: float) -> None:
    assert _Strip(start).scroll(delta) == start


def test_a_notch_past_an_end_is_not_saved_up() -> None:
    strip = _Strip(4)
    strip.scroll(_DOWN)
    strip.scroll(_DOWN)

    assert strip.scroll(_UP) == 3


def test_fractions_add_up_to_one_step_per_notch() -> None:
    strip = _Strip(1)

    assert [strip.scroll(-0.1) for _ in range(20)][8:11] == [1, 2, 2]
    assert strip.current == 3


def test_reversing_drops_the_remainder() -> None:
    strip = _Strip(2)
    strip.scroll(-0.75)

    assert [strip.scroll(0.5), strip.scroll(0.5)] == [2, 1]


@pytest.mark.parametrize(("at", "hovered"), [(_PAST_STRIP, True), (_ON_STRIP, False)])
def test_leaving_the_strip_drops_the_remainder(
    at: tuple[float, float], hovered: bool
) -> None:
    strip = _Strip(1)
    strip.scroll(-0.75)
    strip.scroll(0.0, at, hovered=hovered)

    assert strip.scroll(-0.5) == 1


@pytest.mark.parametrize(("at", "hovered"), [(_PAST_STRIP, True), (_ON_STRIP, False)])
def test_the_wheel_elsewhere_or_under_a_popup_changes_nothing(
    at: tuple[float, float], hovered: bool
) -> None:
    assert _Strip(2).scroll(_DOWN, at, hovered=hovered) == 2


def test_a_fifth_room_is_visited_while_it_has_a_chip() -> None:
    assert _Strip(4, count=5).scroll(_DOWN) == 5
