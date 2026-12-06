"""FrameGenerations — which showing of a frame id the Hub is on (DES-109).

Owners reuse frame ids: the terminal helper shows every shell as ``terminal``. A
generation is a counter per frame id that moves up each time the frame is first
shown, so a notice for an ended frame can be told from the frame that replaced it.
"""

from __future__ import annotations

from typing import Self, final

__all__ = ["FrameGenerations"]


@final
class FrameGenerations:
    """``frame_id → generation``, starting at 1 for the first showing."""

    _held: dict[str, int]
    __slots__ = ("_held",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._held = {}
        return self

    def next(self, frame_id: str) -> int:
        """Start a new showing of ``frame_id`` and return its generation."""
        self._held[frame_id] = self._held.get(frame_id, 0) + 1
        return self._held[frame_id]

    def current(self, frame_id: str) -> int:
        """Return the generation now showing, or 0 if it was never shown."""
        return self._held.get(frame_id, 0)
