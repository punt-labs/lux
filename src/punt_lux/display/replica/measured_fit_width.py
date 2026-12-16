"""MeasuredFitWidth — the width ImGui measured a table's columns to need."""

from __future__ import annotations

from typing import Self, final

__all__ = ["MeasuredFitWidth"]


@final
class MeasuredFitWidth:
    """Remember the width ImGui measured a table's columns to need.

    A table in a window that wraps its content is given this width, so it wraps
    the columns exactly. Until ImGui has measured, the width is ``0`` and the
    caller estimates one from the text.
    """

    _pixels: float
    __slots__ = ("_pixels",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._pixels = 0.0
        return self

    @property
    def pixels(self) -> float:
        """Return the measured width in pixels, ``0`` before the first measure."""
        return self._pixels

    def record(self, pixels: float) -> None:
        """Remember ``pixels`` as the width the columns need."""
        self._pixels = pixels
