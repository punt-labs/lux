"""RoomChips -- what each Room's chip says and how wide it is, left to right.

``imgui`` is typed ``Any``: imgui_bundle ships no type stubs. It measures text.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar, Self, final

from punt_lux.display.theme.scale import Scale

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.display.tiling.room import RoomEntry

__all__ = ["Chip", "RoomChips"]


@dataclass(frozen=True, slots=True)
class Chip:
    """One Room's chip: the stretch it covers and where its words go."""

    room: RoomEntry
    left: float
    width: float
    number_x: float
    name_x: float  # where the name's first letter goes, shown or typed
    name: str  # as the chip shows it; empty when bare or left out

    @property
    def right(self) -> float:
        """Return the x the chip ends at."""
        return self.left + self.width


@final
class RoomChips:
    """Lay one chip per Room from ``left``.

    A bare number is a square chip, widened only when its digits would crowd the
    sides. The number is centred in that box in every chip, so naming a Room or
    opening its field leaves it where it was. When the named chips would pass
    ``max_right``, every name but the current Room's is left out. A chip is never
    left out.
    """

    SIDE: ClassVar[float] = 20.0
    PADDING: ClassVar[float] = 8.0
    _NUMBER_PADDING: ClassVar[float] = 6.0  # the widest digit still fits SIDE
    _NAME_GAP: ClassVar[float] = 10.0  # number to name, field box included
    _GAP: ClassVar[float] = 4.0
    # What the edit field needs: room to read most of a full name.
    FIELD: ClassVar[float] = 176.0

    _chips: tuple[Chip, ...]
    __slots__ = ("_chips",)

    def __new__(
        cls,
        imgui: Any,
        rooms: tuple[RoomEntry, ...],
        span: tuple[float, float],  # (left, max_right)
        *,
        is_naming: bool,
    ) -> Self:
        self = super().__new__(cls)
        left, max_right = span
        chips = cls._laid(imgui, rooms, left, is_naming=is_naming, keeps_names=True)
        if chips and chips[-1].right > max_right:
            chips = cls._laid(
                imgui, rooms, left, is_naming=is_naming, keeps_names=False
            )
        self._chips = chips
        return self

    def __iter__(self) -> Iterator[Chip]:
        return iter(self._chips)

    @property
    def right(self) -> float:
        """Return the x the last chip ends at."""
        return self._chips[-1].right

    @classmethod
    def _laid(
        cls,
        imgui: Any,
        rooms: tuple[RoomEntry, ...],
        left: float,
        *,
        is_naming: bool,
        keeps_names: bool,
    ) -> tuple[Chip, ...]:
        chips: list[Chip] = []
        side = Scale.px(cls.SIDE)
        for room in rooms:
            digits = imgui.calc_text_size(str(room.number)).x
            box = max(side, digits + 2 * Scale.px(cls._NUMBER_PADDING))
            number_x = left + int((box - digits) * 0.5)
            name_x = number_x + digits + Scale.px(cls._NAME_GAP)
            named = bool(room.name) and (keeps_names or room.is_current)
            name = room.name if named else ""
            width = box
            if is_naming and room.is_current:
                name = ""  # the field stands where the name was
                width = number_x - left + digits + Scale.px(cls.PADDING + cls.FIELD)
            elif named:
                words = imgui.calc_text_size(name).x
                width = name_x - left + words + Scale.px(cls.PADDING)
            chips.append(Chip(room, left, width, number_x, name_x, name))
            left += width + Scale.px(cls._GAP)
        return tuple(chips)
