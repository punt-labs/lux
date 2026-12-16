"""Text colours for a table cell: a pushed colour, or the theme's own."""

from __future__ import annotations

from typing import Protocol, Self, final

from imgui_bundle import imgui

from punt_lux.display.renderers._color import parse_hex_color

__all__ = ["Rgba", "RgbaText", "TextColor", "ThemeText"]

type Rgba = tuple[float, float, float, float]


class TextColor(Protocol):
    """A cell's text colour, applying itself around the cell's paint."""

    def push(self) -> None:
        """Make this the text colour until ``pop``."""

    def pop(self) -> None:
        """Undo ``push``."""


@final
class ThemeText:
    """The theme's text colour: nothing is pushed, so nothing is popped."""

    __slots__ = ()

    def push(self) -> None:
        """Leave the theme's text colour alone."""

    def pop(self) -> None:
        """Leave the theme's text colour alone."""

    def __eq__(self, other: object) -> bool:
        return isinstance(other, ThemeText)

    def __hash__(self) -> int:
        return hash(ThemeText)

    def __repr__(self) -> str:
        return "ThemeText()"


@final
class RgbaText:
    """An explicit text colour, pushed as ImGui's text style colour."""

    _rgba: Rgba
    __slots__ = ("_rgba",)

    def __new__(cls, rgba: Rgba) -> Self:
        self = super().__new__(cls)
        self._rgba = rgba
        return self

    @classmethod
    def from_hex(cls, hex_color: str) -> TextColor:
        """Return the wire colour ``hex_color``; empty is the theme's.

        Raises:
            ValueError: ``hex_color`` is neither empty nor a readable colour.
        """
        if not hex_color:
            return ThemeText()
        rgba = parse_hex_color(hex_color)
        if rgba is None:
            msg = f"unreadable colour: {hex_color!r}"
            raise ValueError(msg)
        return cls(rgba)

    def push(self) -> None:
        """Push the colour as the text colour."""
        imgui.push_style_color(imgui.Col_.text, imgui.ImVec4(*self._rgba))

    def pop(self) -> None:
        """Pop the colour ``push`` set."""
        imgui.pop_style_color()

    def __eq__(self, other: object) -> bool:
        return isinstance(other, RgbaText) and other._rgba == self._rgba

    def __hash__(self) -> int:
        return hash((RgbaText, self._rgba))

    def __repr__(self) -> str:
        return f"RgbaText({self._rgba!r})"
