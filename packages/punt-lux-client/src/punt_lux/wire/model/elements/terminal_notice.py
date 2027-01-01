"""The one short line a terminal element may show over its screen."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

__all__ = ["TerminalNotice"]

_MAX_CHARS: Final = 80


@dataclass(frozen=True, slots=True)
class TerminalNotice:
    """Text as anyone wrote it, and the line a terminal can show of it."""

    text: str

    @property
    def line(self) -> str:
        """Return one line of printable characters, at most eighty of them."""
        words = " ".join(self.text.split())
        return "".join(char for char in words if char.isprintable())[:_MAX_CHARS]
