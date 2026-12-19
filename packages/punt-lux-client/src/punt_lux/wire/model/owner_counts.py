"""The numbers an owner process puts on what it sends: show request ids and pushes.

Both are a process nonce plus a counter. An owner that restarts keeps its
connection identity but draws a new nonce and restarts its counters, so the pair,
never the counter alone, tells its requests from those of the process before it.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

__all__ = ["PushNumber", "ShowRequestId"]


class ShowRequestId(BaseModel):
    """Name one show an owner process sent, so it can ask what became of it."""

    model_config = ConfigDict(frozen=True)

    nonce: str = Field(min_length=1)
    number: int = Field(ge=1)


class PushNumber(BaseModel):
    """Order the pushes of one owner process: the Hub applies a newer one only."""

    model_config = ConfigDict(frozen=True)

    nonce: str = Field(min_length=1)
    number: int = Field(ge=1)

    def supersedes(self, held: PushNumber) -> bool:
        """Return whether this push is newer than ``held``, or from another process.

        A different nonce is a different owner process, whose numbers start again,
        so its push applies whatever its number.
        """
        return self.nonce != held.nonce or self.number > held.number
