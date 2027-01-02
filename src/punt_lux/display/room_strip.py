"""RoomStrip -- the Rooms' chips at the left of the dock bar.

``imgui`` is typed ``Any``: imgui_bundle ships no type stubs. Chips are painted
in the dock bar's window and hit-tested against the mouse position, as the
docked pills are; the bar decides whether a click reaches them.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

from imgui_bundle import ImVec2

from punt_lux.display.room_chips import RoomChips
from punt_lux.display.theme.look_dot import LookDot
from punt_lux.display.theme.scale import Scale
from punt_lux.display.theme.worn_palette import WornPalette
from punt_lux.display.tiling.tile_action import MoveToRoom, NameRoom, SwitchRoom

if TYPE_CHECKING:
    from punt_lux.display.room_chips import Chip
    from punt_lux.display.room_wheel import RoomWheel
    from punt_lux.display.theme.name_field import NameField
    from punt_lux.display.theme.palette import Rgba
    from punt_lux.display.tiling.room import RoomEntry
    from punt_lux.display.tiling.tile_action import LayoutAction

__all__ = ["ChipPairs", "RoomStrip"]


@final
class ChipPairs:
    """Remember, across frames, whether a double-click began on a chip.

    Chips move between its two clicks, so the second says nothing of where
    the first one went.
    """

    _began_on_chip: bool
    __slots__ = ("_began_on_chip",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._began_on_chip = False
        return self

    def completes(self, imgui: Any, *, on_chip: bool) -> bool:
        """Return whether this frame's click ends a pair begun on a chip."""
        left = imgui.MouseButton_.left
        if not imgui.is_mouse_clicked(left):
            return False
        if imgui.is_mouse_double_clicked(left):
            return self._began_on_chip
        self._began_on_chip = on_chip
        return False


@final
class RoomStrip:
    """Paint one chip per Room and say what a click on one asks for.

    A click goes to the Room, a double-click names it, and a right click sends
    the selected frame there. The current Room's chip holds the name field while
    one is open, and clicks on that chip are the field's.
    """

    _imgui: Any  # the caller's imgui module; imgui_bundle ships no type stubs
    _chips: RoomChips
    _origin: ImVec2
    _field: NameField | None  # PY-TS-14 OK: None is no field open
    __slots__ = ("_chips", "_field", "_imgui", "_origin")

    def __new__(
        cls,
        imgui: Any,
        chips: RoomChips,
        origin: ImVec2,
        field: NameField | None,  # PY-TS-14 OK: None is no field open
    ) -> Self:
        self = super().__new__(cls)
        self._imgui = imgui
        self._chips = chips
        self._origin = origin
        self._field = field
        return self

    @property
    def right(self) -> float:
        """Return the x the last chip ends at."""
        return self._chips.right

    def paint(self, draw: Any) -> None:
        """Fill each chip and write its words; a hovered chip is ringed."""
        imgui = self._imgui
        side = Scale.px(RoomChips.SIDE)
        for chip in self._chips:
            low = ImVec2(chip.left, self._origin.y)
            high = ImVec2(chip.right, low.y + side)
            fill, ink, mark = self._colours(chip.room)
            draw.add_rect_filled(low, high, self._u32(fill))
            if not chip.room.is_current and self._is_over(chip):
                draw.add_rect(low, high, self._u32(WornPalette.current().control))
            number = str(chip.room.number)
            top = low.y + (side - imgui.calc_text_size(number).y) * 0.5
            draw.add_text(ImVec2(chip.number_x, top), self._u32(ink), number)
            if chip.name:
                draw.add_text(ImVec2(chip.name_x, top), self._u32(ink), chip.name)
            if chip.room.is_marked:
                self._paint_mark(LookDot.inked(imgui, mark), draw, high)
            if self._field is not None and chip.room.is_current:
                edge = Scale.px(1.0)
                self._field.render(
                    imgui,
                    ImVec2(chip.name_x, low.y + edge),
                    chip.right - edge,
                    side - edge * 2.0,
                )

    def _paint_mark(self, dot: LookDot, draw: Any, high: ImVec2) -> None:
        """Dot a chip's top right corner: something new waits in that Room."""
        inset = LookDot.radius() + Scale.px(1.0)
        top = high.y - Scale.px(RoomChips.SIDE)
        dot.paint(draw, high.x - inset, top + inset)

    @property
    def is_over_a_chip(self) -> bool:
        """Return whether the pointer is on a chip, the field's apart."""
        return any(
            self._is_over(chip) and not self._holds_field(chip) for chip in self._chips
        )

    def clicked(self, *, completes_pair: bool) -> tuple[LayoutAction, ...]:
        """Return what this frame's click in the bar asks of the Rooms.

        The second click of a double-click begun on a chip names the Room now
        on screen, wherever in the bar it lands.
        """
        if completes_pair:
            return (NameRoom(),)
        imgui = self._imgui
        left = imgui.is_mouse_clicked(imgui.MouseButton_.left)
        right = imgui.is_mouse_clicked(imgui.MouseButton_.right)
        for chip in self._chips:
            if not self._is_over(chip) or self._holds_field(chip):
                continue
            if left:
                return (SwitchRoom(chip.room.number),)
            if right:
                return (MoveToRoom(chip.room.number),)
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
        rooms = [chip.room for chip in self._chips]
        here = next(i for i, room in enumerate(rooms) if room.is_current)
        there = min(max(here - notches, 0), len(rooms) - 1)
        return () if there == here else (SwitchRoom(rooms[there].number),)

    def _colours(self, room: RoomEntry) -> tuple[Rgba, Rgba, Rgba]:
        """Return a chip's fill, text and dot colours by what its Room holds."""
        palette = WornPalette.current()
        if room.is_current:
            # The chip is filled: only the number's ink shows on it.
            return palette.ink, palette.on_ink, palette.on_ink
        words = palette.text if room.has_frames else palette.dim
        return palette.chip, words, palette.text

    def _u32(self, colour: Rgba) -> int:
        imgui = self._imgui
        return int(imgui.get_color_u32(imgui.ImVec4(*colour.as_tuple())))

    def _holds_field(self, chip: Chip) -> bool:
        return self._field is not None and chip.room.is_current

    def _is_over_strip(self) -> bool:
        mouse = self._imgui.get_mouse_pos()
        return bool(
            self._origin.x <= mouse.x < self.right
            and self._origin.y <= mouse.y <= self._origin.y + Scale.px(RoomChips.SIDE)
        )

    def _is_over(self, chip: Chip) -> bool:
        mouse = self._imgui.get_mouse_pos()
        return bool(
            chip.left <= mouse.x < chip.right
            and self._origin.y <= mouse.y <= self._origin.y + Scale.px(RoomChips.SIDE)
        )
