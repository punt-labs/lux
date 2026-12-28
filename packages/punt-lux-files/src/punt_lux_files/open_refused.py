"""The refusal to open a file or folder."""

from __future__ import annotations

from typing import Self, final

from punt_lux.kernel.read_refusal import ReadRefusalError

from .screen_text import ScreenText

__all__ = ["OpenRefusedError"]


@final
class OpenRefusedError(Exception):
    """A file or folder was not opened; ``str()`` is the line to show."""

    @classmethod
    def from_read(cls, refusal: ReadRefusalError) -> Self:
        """Word a refused read, with any file name in it made safe to draw."""
        return cls(str(ScreenText(str(refusal))))
