"""LogRoom -- which logs in the arrived scenes may take the room left below."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.renderers.imgui.flow_room import Flow
from punt_lux.wire.model.elements.log import LogElement

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = ["LogRoom"]


@final
class LogRoom:
    """Remember which logs have nothing painted below them.

    A log that is last takes all the height its frame has left, so enlarging the
    frame shows more lines. A log with something after it in the same flow keeps
    its natural height, so a button or status line below stays in view. The
    children of a columns group sit side by side, so each is last in its own
    column, and a tab bar paints one tab at a time, so each tab is its own flow;
    every other container stacks its children.
    """

    __slots__ = ("_last_ids",)

    _last_ids: frozenset[str]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._last_ids = frozenset()
        return self

    def assign(self, elements: Sequence[object]) -> None:
        """Record which logs under ``elements`` are last in their flow."""
        last: set[str] = set()
        not_last: set[str] = set()
        for placed in Flow.of_scene().walk(elements):
            if isinstance(log := placed.element, LogElement):
                (last if placed.is_last else not_last).add(log.id)
        self._last_ids = (self._last_ids - not_last) | last

    def fills(self, log: LogElement) -> bool:
        """Return whether ``log`` is last in its flow and may take the room left."""
        return log.id in self._last_ids
