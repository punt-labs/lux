"""AppliedWidths — the column widths last applied to one table."""

from __future__ import annotations

from typing import Self, final

__all__ = ["AppliedWidths"]


@final
class AppliedWidths:
    """Remember the widths applied to a table, and say when new ones differ."""

    # None = no widths recorded (a fresh table, or its record was lost); () is a
    # recorded "no explicit widths".
    _widths: tuple[float, ...] | None
    __slots__ = ("_widths",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._widths = None
        return self

    def record(self, widths: tuple[float, ...]) -> bool:
        """Record ``widths``; return whether they replaced different ones.

        The first record, for a fresh table or one whose record was lost, is
        adopted rather than reported as a change.
        """
        previous = self._widths
        self._widths = widths
        return previous not in (None, widths)
