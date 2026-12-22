"""TileBorder -- a tile's border, bright when selected and dim otherwise."""

from __future__ import annotations

from types import TracebackType
from typing import TYPE_CHECKING, Any, Self, final

if TYPE_CHECKING:
    from punt_lux.display.theme.lux_theme import LuxTheme

__all__ = ["TileBorder"]


@final
class TileBorder:
    """Push the theme's border for one tile around the tile's ``begin``.

    Entering pushes the style entries; leaving pops them.
    """

    _imgui: Any  # imgui_bundle ships no type stubs
    _theme: LuxTheme
    _is_selected: bool
    __slots__ = ("_imgui", "_is_selected", "_theme")

    def __new__(cls, imgui: Any, theme: LuxTheme, *, is_selected: bool) -> Self:
        """Build a border that paints ``theme`` through ``imgui``."""
        self = super().__new__(cls)
        self._imgui = imgui
        self._theme = theme
        self._is_selected = is_selected
        return self

    def __enter__(self) -> None:
        imgui = self._imgui
        colour = self._theme.border_for(is_selected=self._is_selected)
        imgui.push_style_color(imgui.Col_.border.value, colour.as_tuple())
        imgui.push_style_var(
            imgui.StyleVar_.window_border_size.value, self._theme.border_size
        )
        imgui.push_style_var(
            imgui.StyleVar_.window_rounding.value, self._theme.rounding
        )

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._imgui.pop_style_var(2)
        self._imgui.pop_style_color()
