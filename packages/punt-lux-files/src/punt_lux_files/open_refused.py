"""The refusal to open a file or folder."""

from __future__ import annotations

from typing import Literal, Self, final

from punt_lux.kernel.read_refusal import ReadReason, ReadRefusalError

from .screen_text import ScreenText

__all__ = ["OpenRefusedError"]


@final
class OpenRefusedError(Exception):
    """A file or folder was not opened; ``str()`` is the line to show."""

    # Both constructor values stay in ``args``, so a copied refusal keeps them.
    def __str__(self) -> str:
        """Return the words to show."""
        return str(self.args[0])

    @property
    def reason(self) -> ReadReason | Literal["unsupported_link", "unsendable"]:
        """Return which rule refused."""
        reason: ReadReason | Literal["unsupported_link", "unsendable"] = self.args[1]
        return reason

    @classmethod
    def from_read(cls, refusal: ReadRefusalError) -> Self:
        """Word a refused read, with any file name in it made safe to draw."""
        return cls(str(ScreenText(str(refusal))), refusal.reason)

    @classmethod
    def unsupported_link(cls) -> Self:
        """Refuse an address that names no file, such as ``mailto:``."""
        words = "Not opened: Files does not open that kind of link."
        return cls(words, "unsupported_link")

    @classmethod
    def unsendable_name(cls) -> Self:
        """Refuse a name the Display cannot be sent."""
        return cls("Not opened: its name is not UTF-8.", "unsendable")
