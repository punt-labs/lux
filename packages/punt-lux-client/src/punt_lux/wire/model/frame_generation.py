"""FrameGeneration — which showing of a frame id, unique across Hub restarts (DES-109).

Owners reuse frame ids, so a notice for an ended frame must be told from the frame
that replaced it. A generation pairs the Hub's per-boot id with a counter: within one
boot the counter orders showings; across boots the ids differ, so a restarted Hub
that counts from 1 again never looks older than a generation an owner still holds.
"""

from __future__ import annotations

from typing import Self

from pydantic import BaseModel, ConfigDict

__all__ = ["FrameGeneration"]


class FrameGeneration(BaseModel):
    """One showing of a frame id: the Hub boot that counted it, and its number."""

    model_config = ConfigDict(frozen=True)

    boot: str
    serial: int

    def supersedes(self, other: Self) -> bool:
        """Return whether this is a later showing than ``other`` of the same boot."""
        return self.boot == other.boot and self.serial > other.serial

    @classmethod
    def from_wire(cls, raw: object) -> Self:
        """Return the generation ``raw`` names, refusing any wrongly typed field.

        Strict, so a JSON ``true`` is not serial 1 and a string is not a number.

        Raises:
            ValidationError: ``raw`` is not a mapping of a string ``boot`` and an
                integer ``serial``.
        """
        return cls.model_validate(raw, strict=True)

    @classmethod
    def never_shown(cls) -> Self:
        """Return the generation of a frame no Hub has shown.

        No live generation equals it, so a close that carries it is always refused.
        """
        return cls(boot="", serial=0)
