"""SplitAxis -- where a split's two panes and its divider go, one way or the other.

``StackedSplit`` here puts them one above the other; ``SideSplit`` in
``side_split`` puts them left and right. Which pane opens, how it is measured and
what the divider looks like all follow the axis; remembering the position does
not, and stays with the renderer.
"""

from __future__ import annotations

from typing import ClassVar, Protocol, Self, final

from imgui_bundle import imgui

__all__ = ["SplitAxis", "SplitDivider", "StackedSplit"]


class SplitAxis(Protocol):
    """One frame's geometry of a two-pane split along one axis."""

    def open_first(self, element_id: str, ratio: float) -> None:
        """Open the first pane at ``ratio`` of the room, within the floors."""
        ...

    def divider(self, element_id: str) -> float:
        """Draw the divider; return the first pane's share after any drag.

        Returns the share the frame opened with when nobody is dragging it.
        """
        ...

    def open_second(self, element_id: str) -> None:
        """Open the second pane in the room left."""
        ...


@final
class SplitDivider:
    """A one-pixel line between two panes that the person drags.

    ImGui colours it as it does a frame border: it brightens under the pointer
    and again while held. It is grabbed a few pixels either side, which only
    works over a gap neither pane covers.
    """

    LINE: ClassVar[float] = 1.0
    # How far either side of the line the pointer still takes hold.
    REACH: ClassVar[float] = 4.0
    GAP: ClassVar[float] = LINE + 2 * REACH
    # Long enough that the pointer passing over does not flash the line.
    _HOVER_DELAY: ClassVar[float] = 0.04

    __slots__ = ()

    @classmethod
    def drag(
        cls,
        element_id: str,
        line: imgui.internal.ImRect,
        sizes: tuple[float, float],
        floors: tuple[float, float],
    ) -> tuple[bool, float, float]:
        """Draw ``line``; return whether it is held and the two pane sizes.

        A line taller than it is wide is dragged sideways, any other up and down.
        """
        is_upright = line.get_height() > line.get_width()
        return imgui.internal.splitter_behavior(
            line,
            imgui.get_id(f"{element_id}##split-divider"),
            imgui.internal.Axis.x if is_upright else imgui.internal.Axis.y,
            *sizes,
            *floors,
            cls.REACH,
            cls._HOVER_DELAY,
        )


@final
class StackedSplit:
    """A first pane above a second, with the divider between them."""

    # Usable-height floors for each pane, in text lines.
    _FIRST_LINES: ClassVar[int] = 4
    _SECOND_LINES: ClassVar[int] = 3

    _first: float
    _second: float
    _ratio: float
    __slots__ = ("_first", "_ratio", "_second")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._first = 0.0
        self._second = 0.0
        self._ratio = 0.0
        return self

    def open_first(self, element_id: str, ratio: float) -> None:
        """Open the top pane, its height clamped so neither pane collapses."""
        floors = self._min_first() + self._min_second()
        # ImGui spaces the gap from the pane above it and the one below, which
        # keeps the line clear of the border of a table that fills its pane.
        spacing = 2 * imgui.get_style().item_spacing.y
        room = imgui.get_content_region_avail().y - SplitDivider.GAP - spacing
        usable = max(room, floors)
        ceiling = max(usable - self._min_second(), self._min_first())
        self._first = min(max(ratio * usable, self._min_first()), ceiling)
        self._second = usable - self._first
        self._ratio = ratio
        imgui.begin_child(f"{element_id}##split-top", imgui.ImVec2(0.0, self._first))

    def divider(self, element_id: str) -> float:
        """Draw the line, apply a drag to the heights, and return the share."""
        pos = imgui.get_cursor_screen_pos()
        width = imgui.get_content_region_avail().x
        top = pos.y + SplitDivider.REACH
        held, first, second = SplitDivider.drag(
            element_id,
            imgui.internal.ImRect(pos.x, top, pos.x + width, top + SplitDivider.LINE),
            (self._first, self._second),
            (self._min_first(), self._min_second()),
        )
        # A click that moves nothing is not a choice of position.
        if held and first != self._first and first + second > 0.0:
            self._ratio = first / (first + second)
        self._first, self._second = first, second
        imgui.dummy(imgui.ImVec2(width, SplitDivider.GAP))
        return self._ratio

    def open_second(self, element_id: str) -> None:
        """Open the bottom pane at the remaining height."""
        imgui.begin_child(
            f"{element_id}##split-bottom", imgui.ImVec2(0.0, self._second)
        )

    def _min_first(self) -> float:
        return self._FIRST_LINES * imgui.get_text_line_height_with_spacing()

    def _min_second(self) -> float:
        return self._SECOND_LINES * imgui.get_text_line_height_with_spacing()
