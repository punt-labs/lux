"""LogRoom -- which scrolling views may take the room left below them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final
from weakref import WeakSet

from punt_lux.display.renderers.imgui.flow_room import Flow
from punt_lux.wire.model.elements.log import LogElement
from punt_lux.wire.model.elements.tree import TreeElement

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = ["LogRoom"]


@final
class LogRoom:
    """Remember which logs and trees have nothing painted below them.

    A filtered tree scrolls under its box as a log scrolls, and follows the same
    rule. A log that is last takes all the height its frame has left, so enlarging the
    frame shows more lines. A log with something after it in the same flow keeps
    its natural height, so a button or status line below stays in view. The
    children of a columns group sit side by side, so each is last in its own
    column, and a tab bar paints one tab at a time, so each tab is its own flow;
    every other container stacks its children.

    A view is remembered as the object that arrived, not by its id: two scenes may
    each hold a log called "log".
    """

    __slots__ = ("_last",)

    _last: WeakSet[LogElement | TreeElement]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._last = WeakSet()
        return self

    def assign(self, elements: Sequence[object]) -> None:
        """Record which logs and trees under ``elements`` are last in their flow."""
        for placed in Flow.of_scene().walk(elements):
            if isinstance(view := placed.element, (LogElement, TreeElement)):
                if placed.is_last:
                    self._last.add(view)
                else:
                    self._last.discard(view)

    def fills(self, view: LogElement | TreeElement) -> bool:
        """Return whether ``view`` is last in its flow and may take the room left."""
        return view in self._last
