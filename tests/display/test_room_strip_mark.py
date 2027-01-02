"""The dot on the chip of a Room with something not yet seen."""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from typing import cast
from unittest.mock import MagicMock, Mock

from imgui_bundle import ImVec2

from punt_lux.display.room_chips import RoomChips
from punt_lux.display.room_strip import RoomStrip
from punt_lux.display.theme.scale import Scale
from punt_lux.display.theme.worn_palette import WornPalette
from punt_lux.display.tiling.room import RoomEntry


class _Chips:
    """An unmarked chip and then a marked one, each 20 wide."""

    right = 44.0

    def __iter__(self) -> Iterator[SimpleNamespace]:
        for number, left in ((1, 0.0), (2, 24.0)):
            yield SimpleNamespace(
                room=RoomEntry(number, False, False, is_marked=number == 2),
                left=left,
                right=left + 20.0,
                number_x=left + 6.0,
                name="",
                name_x=left + 20.0,
            )


def test_only_the_marked_chip_gets_a_dot_inside_its_top_right_corner() -> None:
    imgui = MagicMock()
    imgui.calc_text_size.return_value = ImVec2(6, 12)
    imgui.get_mouse_pos.return_value = ImVec2(-1, -1)
    draw = Mock()

    chips = cast("RoomChips", _Chips())
    RoomStrip(imgui, chips, ImVec2(0, 100), None).paint(draw)

    (((centre, radius, _colour), _),) = draw.add_circle_filled.call_args_list
    assert centre.x - radius >= 24.0 and centre.x + radius <= 44.0
    assert centre.x > 34.0
    assert (
        centre.y - radius >= 100.0 and centre.y < 100.0 + Scale.px(RoomChips.SIDE) / 2
    )


def _channels(*rgba: float) -> tuple[float, ...]:
    return rgba


class _CurrentChip:
    """One marked chip, the current Room's."""

    right = 20.0

    def __iter__(self) -> Iterator[SimpleNamespace]:
        yield SimpleNamespace(
            room=RoomEntry(1, True, True, is_marked=True),
            left=0.0,
            right=20.0,
            number_x=6.0,
            name="",
            name_x=20.0,
        )


def test_the_dot_on_the_current_chip_is_the_colour_of_its_number() -> None:
    imgui = MagicMock()
    imgui.calc_text_size.return_value = ImVec2(6, 12)
    imgui.get_mouse_pos.return_value = ImVec2(-1, -1)
    imgui.ImVec4.side_effect = _channels
    imgui.get_color_u32.side_effect = hash
    draw = Mock()

    chips = cast("RoomChips", _CurrentChip())
    RoomStrip(imgui, chips, ImVec2(0, 100), None).paint(draw)

    (((_centre, _radius, colour), _),) = draw.add_circle_filled.call_args_list
    assert colour == hash(WornPalette.current().on_ink.as_tuple())
