"""LogGrowth — how a log's lines changed since the last frame, when they only grew."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.log_lines import LogLines

__all__ = ["LogGrowth"]


@final
class LogGrowth:
    """Lines were appended to ``before``, and the oldest ``trimmed`` were dropped.

    ``LogLines`` is immutable and ``appended`` / ``newest`` share their line
    objects, so ``before``'s last line is found by identity in ``after`` exactly
    when ``after`` grew out of ``before``. The search runs from the newest end
    and meets it after as many steps as lines were added.
    """

    _trimmed: int
    _first_new: int
    __slots__ = ("_first_new", "_trimmed")

    def __new__(cls, trimmed: int, first_new: int) -> Self:
        self = super().__new__(cls)
        self._trimmed = trimmed
        self._first_new = first_new
        return self

    @classmethod
    def between(cls, before: LogLines, after: LogLines) -> LogGrowth | None:
        """Return the growth from ``before`` to ``after``, or ``None`` if unrelated."""
        if not len(before):
            return cls(0, 0)
        last = before[-1]
        for position in range(len(after) - 1, -1, -1):
            if after[position] is last:
                trimmed = len(before) - 1 - position
                return cls(trimmed, position + 1) if trimmed >= 0 else None
        return None

    @property
    def trimmed(self) -> int:
        """Return how many of the oldest lines were dropped."""
        return self._trimmed

    @property
    def first_new(self) -> int:
        """Return the index in the new lines of the first line not seen before."""
        return self._first_new
