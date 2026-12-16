"""DeclaredColumns — the widths and labels last declared for one table."""

from __future__ import annotations

from typing import Self, final

__all__ = ["DeclaredColumns"]

type _Declaration = tuple[tuple[float, ...], tuple[str, ...]]


@final
class DeclaredColumns:
    """Remember a table's declared widths and labels, and say when they change."""

    # None = nothing recorded (a fresh table, or its record was lost). Widths of ()
    # are a recorded "no explicit widths".
    _declared: _Declaration | None
    __slots__ = ("_declared",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._declared = None
        return self

    def record(self, widths: tuple[float, ...], labels: tuple[str, ...]) -> bool:
        """Record the declaration; return whether it replaced a different one.

        The first record, for a fresh table or one whose record was lost, is
        adopted rather than reported as a change.
        """
        previous = self._declared
        self._declared = (widths, labels)
        return previous not in (None, self._declared)
