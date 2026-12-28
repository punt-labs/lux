"""SideSplit -- a left and a right pane with a vertical divider between."""

from __future__ import annotations

from typing import ClassVar, Self, final

from imgui_bundle import imgui

from punt_lux.display.renderers.imgui.split_axis import SplitDivider

__all__ = ["SideSplit"]


@final
class SideSplit:
    """A first pane left of a second, each scrolling by itself."""

    # The narrowest each side stays usable at, in pixels.
    _MIN_FIRST: ClassVar[float] = 220.0
    _MIN_SECOND: ClassVar[float] = 260.0
    # A frame that sizes itself to its content offers no height to fill.
    _MIN_LINES: ClassVar[int] = 12

    _first: float
    _second: float
    _height: float
    _ratio: float
    __slots__ = ("_first", "_height", "_ratio", "_second")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._first = 0.0
        self._second = 0.0
        self._height = 0.0
        self._ratio = 0.0
        return self

    def open_first(self, element_id: str, ratio: float) -> None:
        """Open the left pane, its width clamped to the floors.

        Where both floors do not fit, the room is shared in their proportion, so
        both sides stay on screen and neither covers the other.
        """
        avail = imgui.get_content_region_avail()
        usable = max(avail.x - SplitDivider.GAP, 2.0)
        floors = self._MIN_FIRST + self._MIN_SECOND
        if usable < floors:
            self._first = usable * self._MIN_FIRST / floors
        else:
            ceiling = usable - self._MIN_SECOND
            self._first = min(max(ratio * usable, self._MIN_FIRST), ceiling)
        self._second = usable - self._first
        self._ratio = ratio
        lines = self._MIN_LINES * imgui.get_text_line_height_with_spacing()
        self._height = max(avail.y, lines)
        self._open(f"{element_id}##split-left", self._first)

    def divider(self, element_id: str) -> float:
        """Draw the line beside the left pane; return its share after a drag."""
        left = imgui.get_item_rect_max().x + SplitDivider.REACH
        top = imgui.get_item_rect_min().y
        right, bottom = left + SplitDivider.LINE, top + self._height
        held, first, second = SplitDivider.drag(
            element_id,
            imgui.internal.ImRect(left, top, right, bottom),
            (self._first, self._second),
            # A side already under its floor cannot be dragged smaller.
            (min(self._MIN_FIRST, self._first), min(self._MIN_SECOND, self._second)),
        )
        # A click that moves nothing is not a choice of position.
        if held and first != self._first and first + second > 0.0:
            self._ratio = first / (first + second)
        self._first, self._second = first, second
        imgui.same_line(0.0, SplitDivider.GAP)
        return self._ratio

    def open_second(self, element_id: str) -> None:
        """Open the right pane in the width left."""
        self._open(f"{element_id}##split-right", self._second)

    def _open(self, name: str, width: float) -> None:
        imgui.begin_child(
            name,
            imgui.ImVec2(width, self._height),
            imgui.ChildFlags_.always_use_window_padding.value,
            imgui.WindowFlags_.horizontal_scrollbar.value,
        )
