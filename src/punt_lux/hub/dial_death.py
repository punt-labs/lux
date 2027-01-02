"""DialDeath -- the evidence that the display ended a dial: the scenes it may hold.

When the display ends a dial, the scenes written to that dial and never acked are the
suspects, together with any a Hub-ended or unresponsive dial left behind: they are
what the display held when it died. The dial's own ledger and the carried set are the
only evidence, so whoever discovers the death leaves the same record, which the
replicator charges once. A dial the Hub ended, or one that owed nothing, leaves none.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from punt_lux.hub.dial_ref import UNNAMED, DisplayProcess

if TYPE_CHECKING:
    from punt_lux.wire.model.ids import SceneId

__all__ = ["DialDeath"]


@dataclass(frozen=True, slots=True)
class DialDeath:
    """One display-ended dial: the scenes it may hold, and where it was."""

    suspects: frozenset[SceneId]
    endpoint: str  # the display's label, for the quarantine record's reason
    cause: Literal["display", "unresponsive"]
    connection_id: str = ""  # the dial that left it, so a late dial can be forgiven
    process: DisplayProcess = UNNAMED  # the Display that dial reached

    def __post_init__(self) -> None:
        if not self.suspects:
            msg = "a death with no suspects charges nothing, so it is never recorded"
            raise ValueError(msg)

    def repeats_the_kill_of(self, process: DisplayProcess, charged_to: str) -> bool:
        """Whether a kill of ``process``, charged to one dial, already covers this.

        A dial opened while the process was being killed ends with it, and would
        charge the same scenes a second time.
        """
        return self.process.is_same_as(process) and self.connection_id != charged_to

    def left_unresponsive_by(self, connection_id: str) -> bool:
        """Whether ``connection_id``'s silence, not a display end, left this death."""
        return self.connection_id == connection_id and self.cause == "unresponsive"

    @property
    def reason(self) -> str:
        """Why the suspects were charged, as a quarantine record states it."""
        if self.cause == "unresponsive":
            return f"the display at {self.endpoint} stopped answering"
        return f"the display at {self.endpoint} ended the connection"
