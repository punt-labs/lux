"""RoomStrip -- the Rooms' chips at the left of the dock bar.

``imgui`` is typed ``Any``: imgui_bundle ships no type stubs. Chips are painted
in the dock bar's window and hit-tested against the mouse position, as the
docked pills are; the bar decides whether a click reaches them.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar, Self, final

from imgui_bundle import ImVec2

from punt_lux.display.theme.scale import Scale
from punt_lux.display.theme.worn_palette import WornPalette
from punt_lux.display.tiling.tile_action import MoveToRoom, SwitchRoom

if TYPE_CHECKING:
    from punt_lux.display.room_wheel import RoomWheel
    from punt_lux.display.theme.palette import Rgba
    from punt_lux.display.tiling.room import RoomEntry
    from punt_lux.display.tiling.tile_action import LayoutAction

__all__ = ["RoomStrip"]


@final
class RoomStrip:
    """Paint one chip per Room and say what a click on one asks for.

    A click goes to the Room; a right click sends the selected frame there.
    """

    _SIDE: ClassVar[float] = 20.0
    _GAP: ClassVar[float] = 4.0

    _imgui: Any  # the caller's imgui module; imgui_bundle ships no type stubs
    _rooms: tuple[RoomEntry, ...]
    _origin: ImVec2
    __slots__ = ("_imgui", "_origin", "_rooms")

    def __new__(cls, imgui: Any, rooms: tuple[RoomEntry, ...], origin: ImVec2) -> Self:
        self = super().__new__(cls)
        self._imgui = imgui
        self._rooms = rooms
        self._origin = origin
        return self

    @property
    def right(self) -> float:
        """Return the x the last chip ends at."""
        return self._left_of(len(self._rooms)) - Scale.px(self._GAP)

    def paint(self, draw: Any) -> None:
        """Fill each chip and write its number; a hovered chip is ringed."""
        imgui = self._imgui
        side = Scale.px(self._SIDE)
        for index, room in enumerate(self._rooms):
            low = ImVec2(self._left_of(index), self._origin.y)
            high = ImVec2(low.x + side, low.y + side)
            fill, ink = self._colours(room)
            draw.add_rect_filled(low, high, self._u32(fill))
            if not room.is_current and self._is_over(index):
                draw.add_rect(low, high, self._u32(WornPalette.current().control))
            text = str(room.number)
            size = imgui.calc_text_size(text)
            at = ImVec2(low.x + (side - size.x) * 0.5, low.y + (side - size.y) * 0.5)
            draw.add_text(at, self._u32(ink), text)

    def clicked(self) -> tuple[LayoutAction, ...]:
        """Return what this frame's click on a chip asks for, if anything."""
        imgui = self._imgui
        left = imgui.is_mouse_clicked(imgui.MouseButton_.left)
        right = imgui.is_mouse_clicked(imgui.MouseButton_.right)
        for index, room in enumerate(self._rooms):
            if not self._is_over(index):
                continue
            if left:
                return (SwitchRoom(room.number),)
            if right:
                return (MoveToRoom(room.number),)
        return ()

    def scrolled(self, wheel: RoomWheel, *, hovered: bool) -> tuple[LayoutAction, ...]:
        """Return the Room this frame's wheel movement over the chips asks for.

        Wheel down goes to the next chip and up to the previous, stopping at the
        ends. hovered is false while a menu or popup covers the bar.
        """
        if not (hovered and self._is_over_strip()):
            wheel.reset()
            return ()
        notches = wheel.turn(self._imgui.get_io().mouse_wheel)
        here = next(i for i, room in enumerate(self._rooms) if room.is_current)
        there = min(max(here - notches, 0), len(self._rooms) - 1)
        return () if there == here else (SwitchRoom(self._rooms[there].number),)

    def _colours(self, room: RoomEntry) -> tuple[Rgba, Rgba]:
        """Return a chip's fill and number colour by what its Room holds."""
        palette = WornPalette.current()
        if room.is_current:
            return palette.ink, palette.on_ink
        return palette.chip, palette.text if room.has_frames else palette.dim

    def _u32(self, colour: Rgba) -> int:
        imgui = self._imgui
        return int(imgui.get_color_u32(imgui.ImVec4(*colour.as_tuple())))

    def _left_of(self, index: int) -> float:
        step = Scale.px(self._SIDE) + Scale.px(self._GAP)
        return float(self._origin.x + index * step)

    def _is_over_strip(self) -> bool:
        mouse = self._imgui.get_mouse_pos()
        return bool(
            self._origin.x <= mouse.x < self.right
            and self._origin.y <= mouse.y <= self._origin.y + Scale.px(self._SIDE)
        )

    def _is_over(self, index: int) -> bool:
        mouse = self._imgui.get_mouse_pos()
        side = Scale.px(self._SIDE)
        left = self._left_of(index)
        return bool(
            left <= mouse.x < left + side
            and self._origin.y <= mouse.y <= self._origin.y + side
        )
