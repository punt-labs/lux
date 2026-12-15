"""CommitQueue — the commits whose echoes have not landed, oldest first.

The in-flight queue ``q`` of ``docs/commit_on_idle_reconciliation.tex``. The Hub
echoes a commit by taking its value, in order but possibly coalescing, so a Hub
value equal to a queued commit retires that commit and every older one. Until
the next echo the Hub is still on the value the window expects: the one it held
at the first commit, then the most recent echo. A Hub value equal to that
expectation has not moved, so it retires nothing however often a frame reads it.
Reconciliation is by value equality alone.
"""

from __future__ import annotations

from typing import Self, final

__all__ = ["CommitQueue"]


@final
class CommitQueue[T]:
    """An immutable queue of unechoed commits and the Hub value they expect."""

    _values: tuple[T, ...]
    _expected: T
    __slots__ = ("_expected", "_values")

    def __new__(cls, values: tuple[T, ...], expected: T) -> Self:
        self = super().__new__(cls)
        self._values = values
        self._expected = expected
        return self

    @property
    def values(self) -> tuple[T, ...]:
        """Return the unechoed commits, oldest first."""
        return self._values

    @property
    def expected(self) -> T:
        """Return the Hub value the window expects until the next echo."""
        return self._expected

    @property
    def last(self) -> T:
        """Return the newest commit — the value the field optimistically shows."""
        return self._values[-1]

    def __bool__(self) -> bool:
        return bool(self._values)

    def accepts(self, hub_value: T) -> bool:
        """Return whether ``hub_value`` belongs to this window.

        True for an echo of a queued commit and for the value the window still
        expects; False for an empty queue or an agent override.
        """
        return bool(self._values) and (
            hub_value in self._values or hub_value == self._expected
        )

    def retire(self, hub_value: T) -> Self:
        """Return the queue after the echo ``hub_value``.

        An echo of a queued commit drops it, at its first position, and every older
        one, and becomes the expected value. A Hub value that has not moved from
        the expected one retires nothing, even when it is also queued later, and
        neither does a value that is not queued.
        """
        if hub_value == self._expected or hub_value not in self._values:
            return self
        position = self._values.index(hub_value)
        return type(self)(self._values[position + 1 :], hub_value)

    def appended(self, value: T) -> Self:
        """Return the queue with ``value`` committed after the existing ones."""
        return type(self)((*self._values, value), self._expected)
