"""StopGuard -- what keeps a waiting save from being lost to a stop signal."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["StopGuard", "Unguarded"]


class StopGuard(Protocol):
    """Run a save if the process is told to stop while one is waiting."""

    def arm(self, flush: Callable[[], None]) -> None:
        """Call ``flush`` before a stop takes effect, until :meth:`disarm`."""
        ...

    def disarm(self) -> None:
        """Leave a stop to take effect at once: nothing is waiting."""
        ...


@final
class Unguarded:
    """Guard nothing: a stop takes effect at once."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def arm(self, flush: Callable[[], None]) -> None:
        """Do nothing."""

    def disarm(self) -> None:
        """Do nothing."""
