"""Where Lux opens a frame nobody else has placed, and how long it holds it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar, Self, final

if TYPE_CHECKING:
    from punt_lux.wire.model.geometry import Rect

__all__ = ["CascadeSlot", "WindowHold"]


@final
@dataclass(frozen=True, slots=True)
class CascadeSlot:
    """One step of the diagonal frames open along, held inside the work area.

    A frame that would pass an edge of ``work_area`` moves back inside it; only
    one larger than the area is made smaller. An empty area bounds nothing.
    """

    index: int
    work_area: Rect

    _BASE: ClassVar[tuple[float, float]] = (30.0, 40.0)
    _STEP: ClassVar[tuple[float, float]] = (30.0, 30.0)

    @property
    def top(self) -> float:
        """Return the slot's own top edge, before any move to fit."""
        return self._BASE[1] + self.index * self._STEP[1]

    @property
    def is_bounded(self) -> bool:
        """Return whether there is a work area to stay inside."""
        # A minimised display leaves less than the bars, which bounds nothing.
        return self.work_area.width > 0 and self.work_area.height > 0

    def size(self, width: float, height: float) -> tuple[float, float]:
        """Return the size no larger than the work area; zero stays zero."""
        if not self.is_bounded:
            return width, height
        return min(width, self.work_area.width), min(height, self.work_area.height)

    def position(self, width: float, height: float) -> tuple[float, float]:
        """Return where a window of this size opens: the slot, or back inside."""
        x = self._BASE[0] + self.index * self._STEP[0]
        if not self.is_bounded:
            return x, self.top
        area = self.work_area
        return (
            max(area.x, min(x, area.x + area.width - width)),
            max(area.y, min(self.top, area.y + area.height - height)),
        )


@final
class WindowHold:
    """Whether the current window's place is still Lux's, and keeping it inside.

    Lux holds a window it placed until the user moves or resizes it: while held,
    the window stays inside the work area as its size or the area changes. A place
    the user chose is left alone, except while Lux gives the window another size:
    until that settles, the window stays inside, across and down, unless the user
    hung it over an edge that way. Only their placing or sizing it hangs it, and it
    hangs until it is wholly inside that way again, whatever brought it there. The
    state lives in the window's own ImGui storage. Use between ``begin`` and ``end``.
    """

    _LUX: ClassVar[int] = 1
    _USER: ClassVar[int] = 2
    _REFITTING: ClassVar[int] = 3  # the user's place, at a size not settled yet
    # Passes at one size after which it is settled. Tables and wrapped text are
    # measured again at each width, so a size can hold for a pass and then change.
    _SETTLE_PASSES: ClassVar[int] = 5

    _imgui: Any  # imgui_bundle ships no type stubs
    _area: Rect
    _window: Any  # imgui.internal.Window
    __slots__ = ("_area", "_imgui", "_window")

    def __new__(cls, imgui: Any, work_area: Rect) -> Self:
        self = super().__new__(cls)
        self._imgui = imgui
        self._area = work_area
        self._window = imgui.internal.get_current_window()
        return self

    def forget(self) -> None:
        """Start over: Lux is placing this window anew."""
        self._set_owner(0)

    def refit(self) -> None:
        """Say that Lux gives the window another size from this pass on."""
        if self._owner() == self._USER:
            if self._is_moved():  # let go of in this pass, at the size it had before
                self._note_choice(self._recorded("width"), self._recorded("height"))
            self._set_owner(self._REFITTING)
            at = self._window.pos
            self._note(chosen_x=at.x, chosen_y=at.y)
            self._record()
        self._note(still_passes=0.0)

    def keep_inside(self) -> None:
        """Move, and if need be shrink, a window Lux holds back into the area."""
        if self._is_taken():
            self._hand_to_user()
        match self._owner():
            case self._USER:
                self._note_inside()
                self._record()
            case self._REFITTING:
                self._fit_chosen_place()
            case _:
                self._shrink()
                self._move_to(
                    *self._nearest_inside(self._window.pos.x, self._window.pos.y)
                )
                self._set_owner(self._LUX)
                self._record()

    def restored(self, *, is_returning: bool) -> None:
        """Keep holding a window only if it came back to where Lux had it.

        Any other place is one the user chose or a saved layout restored.

        Args:
            is_returning: The layout put the window here this pass, and it puts a
                window only where the work area holds it.
        """
        if self._owner() == 0 or (is_returning and not self._is_at_record()):
            self._hand_to_user()
        if is_returning:
            self._note(is_inside_x=1.0, is_inside_y=1.0, covered=0.0)
            self._record()

    def _is_taken(self) -> bool:
        """Return whether someone other than Lux has placed or sized the window.

        A click that changes neither place nor size takes nothing.
        """
        if self._window.dock_node is not None:
            return True
        if self._owner() == 0:
            return False
        if self._is_resizing() and not self._is_recorded_size():
            return True
        return self._is_moved()

    def _is_moved(self) -> bool:
        """Return whether the user has dragged the window since the last pass.

        ImGui itself moves a window that would leave the screen, so a new place is
        the user's only while the pointer drags the window there.
        """
        return self._is_dragging() and not self._is_at_record()

    def _is_dragging(self) -> bool:
        moving = self._imgui.get_current_context().moving_window
        return moving is not None and moving.root_window.id_ == self._window.id_

    def _is_resizing(self) -> bool:
        """Return whether the pointer holds a border or a corner grip."""
        window, imgui = self._window, self._imgui
        active = imgui.get_current_context().active_id
        return window.resize_border_held >= 0 or any(
            active == imgui.internal.get_window_resize_corner_id(window, corner)
            for corner in range(4)
        )

    def _fit_chosen_place(self) -> None:
        """Move the window no further from the user's place than its size needs.

        An edge the user had hung the window over does not hold it, but a menu bar
        that grows covers no more of the window than the user had put under it.
        """
        chosen_x, chosen_y = self._recorded("chosen_x"), self._recorded("chosen_y")
        x, y = self._nearest_inside(chosen_x, chosen_y)
        highest = self._area.y - self._recorded("covered")
        self._move_to(
            x if self._recorded("is_inside_x") else chosen_x,
            y if self._recorded("is_inside_y") else max(chosen_y, highest),
        )
        still = self._recorded("still_passes") + 1 if self._is_recorded_size() else 0.0
        if still >= self._SETTLE_PASSES:
            self._end_refit()
        self._note(still_passes=still)
        self._record()

    def _hand_to_user(self) -> None:
        """Take the window's place as the user's choice, edges and all."""
        size = self._window.size_full
        self._set_owner(self._USER)
        self._note_choice(size.x, size.y)

    def _note_choice(self, width: float, height: float) -> None:
        """Note which ways a window this large is inside, and what the bar covers."""
        is_inside_x, is_inside_y = self._held_ways(width, height)
        self._note(is_inside_x=float(is_inside_x), is_inside_y=float(is_inside_y))
        self._note(covered=max(0.0, self._area.y - self._window.pos.y))

    def _note_inside(self) -> None:
        """Note each way the window is wholly inside, so hung over no edge there."""
        size = self._window.size_full
        is_inside_x, is_inside_y = self._held_ways(size.x, size.y)
        if is_inside_x:
            self._note(is_inside_x=1.0)
        if is_inside_y:
            self._note(is_inside_y=1.0, covered=0.0)

    def _held_ways(self, width: float, height: float) -> tuple[bool, bool]:
        """Return whether the area holds a window this large, across and down."""
        at, area = self._window.pos, self._area
        return (
            area.x <= at.x and at.x + width <= area.x + area.width,
            area.y <= at.y and at.y + height <= area.y + area.height,
        )

    def _end_refit(self) -> None:
        """Give the window back to the user, hung over no more edges than before."""
        self._set_owner(self._USER)
        self._note(covered=max(0.0, self._area.y - self._window.pos.y))
        self._note_inside()

    def _shrink(self) -> None:
        """Make the window no larger than the area."""
        size, area = self._window.size_full, self._area
        width, height = min(size.x, area.width), min(size.y, area.height)
        if (width, height) != (size.x, size.y):
            self._imgui.set_window_size((width, height))

    def _nearest_inside(self, x: float, y: float) -> tuple[float, float]:
        """Return the place nearest this one where the area holds the window."""
        size, area = self._window.size_full, self._area
        return (
            max(area.x, min(x, area.x + area.width - size.x)),
            max(area.y, min(y, area.y + area.height - size.y)),
        )

    def _move_to(self, x: float, y: float) -> None:
        """Move the window and the room its content is laid out in.

        ImGui moves the cursor with the window but not the regions, so content
        that stretches would see the distance moved as room to grow into. The
        frame would then outgrow the area again, pass after pass, to the far edge.
        """
        window = self._window
        dx, dy = x - window.pos.x, y - window.pos.y
        if (dx, dy) == (0.0, 0.0):
            return
        self._imgui.set_window_pos((x, y))
        for region in (
            window.content_region_rect,
            window.work_rect,
            window.parent_work_rect,
        ):
            region.translate((dx, dy))

    def _record(self) -> None:
        at, size = self._window.pos, self._window.size_full
        self._note(x=at.x, y=at.y, width=size.x, height=size.y)

    def _note(self, **values: float) -> None:
        for name, value in values.items():
            self._window.state_storage.set_float(self._key(name), value)

    def _is_at_record(self) -> bool:
        at = self._window.pos
        return (at.x, at.y) == (self._recorded("x"), self._recorded("y"))

    def _is_recorded_size(self) -> bool:
        size = self._window.size_full
        return (size.x, size.y) == (self._recorded("width"), self._recorded("height"))

    def _recorded(self, name: str) -> float:
        return float(self._window.state_storage.get_float(self._key(name), 0.0))

    def _owner(self) -> int:
        return int(self._window.state_storage.get_int(self._key("owner"), 0))

    def _set_owner(self, owner: int) -> None:
        self._window.state_storage.set_int(self._key("owner"), owner)

    def _key(self, name: str) -> int:
        return int(self._imgui.get_id(f"##lux_hold_{name}"))
