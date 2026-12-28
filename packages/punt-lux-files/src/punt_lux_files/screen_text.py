"""Text holding a name from a repository, made safe to draw."""

from __future__ import annotations

from dataclasses import dataclass

from punt_lux.kernel.visibility import Visibility

__all__ = ["ScreenText"]


@dataclass(frozen=True, slots=True)
class ScreenText:
    """Words for the screen: ``str()`` drops what could break or reorder a line.

    A file name may hold newlines or bidirectional controls, which would let it
    read as something other than itself.
    """

    raw: str

    @property
    def is_sendable(self) -> bool:
        """Report whether the words can be sent: a name that is not UTF-8 cannot."""
        return not any("\ud800" <= char <= "\udfff" for char in self.raw)

    def __str__(self) -> str:
        """Return the words without the characters that split or hide text."""
        return "".join(char for char in self.raw if not Visibility.hides(char))
