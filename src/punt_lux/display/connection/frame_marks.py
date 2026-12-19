"""FrameMarks -- which offered frames have fully left a client's buffer."""

from __future__ import annotations

from collections import deque
from typing import Self, final

__all__ = ["FrameMarks"]


@final
class FrameMarks:
    """Remembers, per offered frame, the stream offset at which it ends."""

    _total: int  # bytes of frames appended to the buffer since the start
    _marks: deque[tuple[int, int]]  # (end offset, key), in offer order
    __slots__ = ("_marks", "_total")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._total = 0
        self._marks = deque()
        return self

    def appended(self, length: int) -> None:
        """Count a frame of ``length`` bytes appended to the buffer."""
        self._total += length

    def mark(self, key: int) -> None:
        """Record that the frame appended last was offered as ``key``."""
        self._marks.append((self._total, key))

    def take_left(self, pending: int) -> tuple[int, ...]:
        """Return, and forget, the keys of frames sent, ``pending`` bytes unsent."""
        return self._take_through(self._total - pending)

    def take_all(self) -> tuple[int, ...]:
        """Return, and forget, every remembered key."""
        return self._take_through(self._total)

    def _take_through(self, sent: int) -> tuple[int, ...]:
        sent = min(sent, self._total)
        left: list[int] = []
        while self._marks and self._marks[0][0] <= sent:
            left.append(self._marks.popleft()[1])
        return tuple(left)
