"""A screen that cannot be carried over yet."""

from __future__ import annotations

from typing import Self, final


@final
class ScreenUncapturableError(RuntimeError):
    """A program is in the middle of a sequence too long to carry over.

    It passes: the program finishes the sequence and the screen can be cut.
    """

    @classmethod
    def of(cls, terminal: str) -> Self:
        return cls(
            f"{terminal} is in the middle of a very long escape sequence; try again"
        )
