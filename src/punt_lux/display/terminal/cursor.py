"""Cursor -- the cell, shape, visibility and colour of a terminal's cursor."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Self

from punt_lux.display.terminal.model import RGB
from punt_lux.terminal.ffi import init_sized, lib

if TYPE_CHECKING:
    from pyghostty._ffi import (
        GhosttyRenderStateColorsPointer,
        GhosttyRenderStateCursorPointer,
        GhosttyRenderStateImpl,
        Pointer,
    )

__all__ = ["Cursor", "CursorShape"]

type CursorShape = Literal["block", "bar", "underline", "hollow"]


class Cursor:
    """The cursor as of the last ``read``."""

    _native: GhosttyRenderStateCursorPointer
    _colours: GhosttyRenderStateColorsPointer
    __slots__ = ("_colours", "_native")

    def __new__(cls, colours: GhosttyRenderStateColorsPointer) -> Self:
        """Answer colour questions from ``colours``, which the caller refreshes."""
        self = super().__new__(cls)
        self._native = init_sized("GhosttyRenderStateCursor")
        self._colours = colours
        return self

    def read(self, state: Pointer[GhosttyRenderStateImpl]) -> None:
        """Take the cursor's place and look from an updated render state."""
        key = lib.GHOSTTY_RENDER_STATE_DATA_CURSOR
        lib.ghostty_render_state_get(state, key, self._native)

    @property
    def visible(self) -> bool:
        """Whether the program shows it and it is inside the viewport."""
        return bool(self._native.visible and self._native.viewport_has_value)

    @property
    def cell(self) -> tuple[int, int]:
        """Return the column and row; meaningful only while visible."""
        return self._native.viewport_x, self._native.viewport_y

    def is_among(self, rows: range) -> bool:
        """Return whether it is on one of the viewport's ``rows``, even if hidden."""
        native = self._native
        return bool(native.viewport_has_value) and native.viewport_y in rows

    @property
    def shape(self) -> CursorShape:
        style = self._native.visual_style
        if style == lib.GHOSTTY_RENDER_STATE_CURSOR_VISUAL_STYLE_BLOCK_HOLLOW:
            return "hollow"
        if style == lib.GHOSTTY_RENDER_STATE_CURSOR_VISUAL_STYLE_BAR:
            return "bar"
        if style == lib.GHOSTTY_RENDER_STATE_CURSOR_VISUAL_STYLE_UNDERLINE:
            return "underline"
        return "block"

    @property
    def colour(self) -> RGB:
        """The theme's cursor colour, the program's, or else the text colour."""
        set_one = self._colours.cursor_has_value
        colour = self._colours.cursor if set_one else self._colours.foreground
        return (colour.r, colour.g, colour.b)
