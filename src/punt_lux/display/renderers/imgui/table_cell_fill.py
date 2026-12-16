"""Backgrounds for a table cell: a set colour, or the table's own."""

from __future__ import annotations

from typing import Protocol, Self, final

from imgui_bundle import imgui

from punt_lux.display.renderers._color import parse_hex_color
from punt_lux.display.renderers.imgui.table_text_color import Rgba

__all__ = ["CellFill", "RgbaFill", "ThemeFill"]


class CellFill(Protocol):
    """A cell's background, applying itself to the cell being painted."""

    def apply(self) -> None:
        """Set the current cell's background."""


@final
class ThemeFill:
    """The table's own row background: nothing is set."""

    __slots__ = ()

    def apply(self) -> None:
        """Leave the cell's background alone."""

    def __eq__(self, other: object) -> bool:
        return isinstance(other, ThemeFill)

    def __hash__(self) -> int:
        return hash(ThemeFill)

    def __repr__(self) -> str:
        return "ThemeFill()"


@final
class RgbaFill:
    """An explicit cell background."""

    _rgba: Rgba
    __slots__ = ("_rgba",)

    def __new__(cls, rgba: Rgba) -> Self:
        self = super().__new__(cls)
        self._rgba = rgba
        return self

    @classmethod
    def from_hex(cls, hex_color: str) -> CellFill:
        """Return the wire colour ``hex_color``; empty is the theme's.

        Raises:
            ValueError: ``hex_color`` is neither empty nor a readable colour.
        """
        if not hex_color:
            return ThemeFill()
        rgba = parse_hex_color(hex_color)
        if rgba is None:
            msg = f"unreadable colour: {hex_color!r}"
            raise ValueError(msg)
        return cls(rgba)

    def apply(self) -> None:
        """Set the current cell's background to the colour."""
        imgui.table_set_bg_color(
            imgui.TableBgTarget_.cell_bg,
            imgui.get_color_u32(imgui.ImVec4(*self._rgba)),
        )

    def __eq__(self, other: object) -> bool:
        return isinstance(other, RgbaFill) and other._rgba == self._rgba

    def __hash__(self) -> int:
        return hash((RgbaFill, self._rgba))

    def __repr__(self) -> str:
        return f"RgbaFill({self._rgba!r})"
