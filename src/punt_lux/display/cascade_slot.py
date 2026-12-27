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
    the window stays inside the work area as its size or the area changes. The
    state lives in the window's own ImGui storage. Use between ``begin`` and
    ``end``.
    """

    _LUX: ClassVar[int] = 1
    _USER: ClassVar[int] = 2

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

    def keep_inside(self) -> None:
        """Move, and if need be shrink, a window Lux holds back into the area."""
        if self._owner() == self._USER:
            return
        if self._is_taken():
            self._set_owner(self._USER)
            return
        self._fit()
        self._record()

    def restored(self) -> None:
        """Keep holding a window only if it came back to where Lux had it.

        Any other place is one the user chose or a saved layout restored.
        """
        if self._owner() == self._LUX and self._is_at_record():
            self._record()
        else:
            self._set_owner(self._USER)

    def _is_taken(self) -> bool:
        """Return whether someone other than Lux has placed or sized the window.

        A click that changes neither place nor size takes nothing.
        """
        if self._window.dock_node is not None:
            return True
        if self._owner() != self._LUX:
            return False
        if self._is_resizing() and not self._is_recorded_size():
            return True
        # ImGui itself nudges windows when the display changes size, so a move
        # counts while the area stands, or while the pointer drags the window.
        return not self._is_at_record() and (
            self._is_same_area() or self._is_dragging()
        )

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

    def _fit(self) -> None:
        window, area, imgui = self._window, self._area, self._imgui
        size = window.size_full
        width, height = min(size.x, area.width), min(size.y, area.height)
        if (width, height) != (size.x, size.y):
            imgui.set_window_size((width, height))
        # From where the window is, not its slot: it may have been moved since.
        at = window.pos
        x = max(area.x, min(at.x, area.x + area.width - width))
        y = max(area.y, min(at.y, area.y + area.height - height))
        if (x, y) != (at.x, at.y):
            imgui.set_window_pos((x, y))

    def _record(self) -> None:
        self._set_owner(self._LUX)
        at, size, area = self._window.pos, self._window.size_full, self._area
        for name, value in (
            ("x", at.x),
            ("y", at.y),
            ("width", size.x),
            ("height", size.y),
            ("area_width", area.width),
            ("area_height", area.height),
        ):
            self._window.state_storage.set_float(self._key(name), value)

    def _is_at_record(self) -> bool:
        at = self._window.pos
        return (at.x, at.y) == (self._recorded("x"), self._recorded("y"))

    def _is_recorded_size(self) -> bool:
        size = self._window.size_full
        return (size.x, size.y) == (self._recorded("width"), self._recorded("height"))

    def _is_same_area(self) -> bool:
        area = (self._area.width, self._area.height)
        return area == (
            self._recorded("area_width"),
            self._recorded("area_height"),
        )

    def _recorded(self, name: str) -> float:
        return float(self._window.state_storage.get_float(self._key(name), 0.0))

    def _owner(self) -> int:
        return int(self._window.state_storage.get_int(self._key("owner"), 0))

    def _set_owner(self, owner: int) -> None:
        self._window.state_storage.set_int(self._key("owner"), owner)

    def _key(self, name: str) -> int:
        return int(self._imgui.get_id(f"##lux_hold_{name}"))
