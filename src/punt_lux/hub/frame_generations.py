"""FrameGenerations — which showing of a frame id the Hub is on (DES-109).

A generation pairs this boot's id with a counter per frame id that moves up each
time the frame is first shown. The boot id makes a generation unique across Hub
restarts, so an owner holding one from before a restart never mistakes a notice
from after it for a replay.
"""

from __future__ import annotations

import secrets
from typing import Self, final

from punt_lux.wire.model.frame_generation import FrameGeneration

__all__ = ["FrameGenerations"]


@final
class FrameGenerations:
    """``frame_id → showing counter`` under this boot's id; the first showing is 1."""

    _boot: str
    _held: dict[str, int]
    __slots__ = ("_boot", "_held")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._boot = secrets.token_hex(8)
        self._held = {}
        return self

    def next(self, frame_id: str) -> FrameGeneration:
        """Start a new showing of ``frame_id`` and return its generation."""
        self._held[frame_id] = self._held.get(frame_id, 0) + 1
        return self.generation_of(frame_id)

    def generation_of(self, frame_id: str) -> FrameGeneration:
        """Return the generation now showing; serial 0 if it was never shown."""
        return FrameGeneration(boot=self._boot, serial=self._held.get(frame_id, 0))
