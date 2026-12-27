"""How many programs a stop of the terminal daemon ended, and which."""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from typing import Self, final

from punt_lux.service.handover_files import HandoverOutcome


@final
@dataclass(frozen=True, slots=True)
class EndedPrograms:
    """A count, with the terminals' names when the daemon recorded them."""

    count: int
    names: tuple[str, ...] = ()

    @classmethod
    def expecting(cls, count: int) -> Self:
        """Ready the record of names; call before stopping the daemon."""
        # An unwritable record costs the names, never the stop asked for.
        with contextlib.suppress(OSError):
            HandoverOutcome.begin()
        return cls(count)

    def recorded(self) -> Self:
        """Return this with what the daemon wrote as it stopped."""
        outcome = HandoverOutcome.read()
        names = outcome.terminals if outcome.result == "ended" else ()
        return type(self)(len(names) or self.count, names)

    @property
    def sentence(self) -> str:
        return f"Ended {self}."

    def __str__(self) -> str:
        noun = "terminal" if self.count == 1 else "terminals"
        which = f": {', '.join(self.names)}" if self.names else ""
        return f"{self.count} {noun}{which}"
