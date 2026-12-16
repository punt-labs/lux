"""LogRoom -- which logs in the arrived scenes may take the room left below."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.elements.group import GroupElement
from punt_lux.wire.model.elements.log import LogElement
from punt_lux.wire.model.validation_walk import HasChildElements

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = ["LogRoom"]


@dataclass(frozen=True, slots=True)
class _Flow:
    """Where a run of siblings sits: nothing follows it, and how it lays out."""

    is_last: bool
    is_side_by_side: bool

    def places_last(self, index: int, count: int) -> bool:
        """Return whether child ``index`` of ``count`` has nothing painted after it."""
        return self.is_last and (self.is_side_by_side or index == count - 1)

    @staticmethod
    def inside(elem: HasChildElements, *, is_last: bool) -> _Flow:
        """Return the flow of ``elem``'s children; ``is_last`` is whether it is last."""
        return _Flow(
            is_last=is_last,
            is_side_by_side=isinstance(elem, GroupElement) and elem.layout == "columns",
        )


@final
class LogRoom:
    """Remember which logs have nothing painted below them.

    A log that is last takes all the height its frame has left, so enlarging the
    frame shows more lines. A log with something after it in the same flow keeps
    its natural height, so a button or status line below stays in view. The
    children of a columns group sit side by side, so each is last in its own
    column; every other container stacks its children.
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
        self._walk(elements, _Flow(is_last=True, is_side_by_side=False), last, not_last)
        self._last_ids = (self._last_ids - not_last) | last

    def fills(self, log: LogElement) -> bool:
        """Return whether ``log`` is last in its flow and may take the room left."""
        return log.id in self._last_ids

    @staticmethod
    def _walk(
        elements: Sequence[object],
        flow: _Flow,
        last: set[str],
        not_last: set[str],
    ) -> None:
        """Sort every log under ``elements`` into ``last`` or ``not_last``."""
        for index, elem in enumerate(elements):
            is_last = flow.places_last(index, len(elements))
            if isinstance(elem, LogElement):
                (last if is_last else not_last).add(elem.id)
            elif isinstance(elem, HasChildElements):
                inner = _Flow.inside(elem, is_last=is_last)
                LogRoom._walk(elem.child_elements(), inner, last, not_last)
