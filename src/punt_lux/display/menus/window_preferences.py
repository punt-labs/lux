"""WindowPreferences -- the window settings the display's own menus read and change."""

from __future__ import annotations

from typing import Protocol

__all__ = ["NamedTheme", "WindowPreferences"]


class NamedTheme(Protocol):
    """A theme the window offers: all the menu needs of it is its snake_case name."""

    @property
    def name(self) -> str:
        """The theme's snake_case name, which is what applies it."""
        ...

    @property
    def title(self) -> str:
        """The name a person reads in the menu."""
        ...


class WindowPreferences(Protocol):
    """What the Lux menu needs of the window's settings, structurally.

    :class:`~punt_lux.display.window_settings.WindowSettings` is the one real
    implementation; the menu knows only this shape, so it can be built and read
    without a window on screen.
    """

    @property
    def themes(self) -> list[NamedTheme]:
        """The themes the window offers."""
        ...

    @property
    def current_theme(self) -> str:
        """The snake_case name of the theme in force."""
        ...

    @property
    def decorated(self) -> bool:
        """Whether the window has its title bar."""
        ...

    @property
    def opacity(self) -> float:
        """The window's opacity, 0.0 transparent to 1.0 opaque."""
        ...

    @property
    def font_scale(self) -> float:
        """The scale every font is drawn at."""
        ...

    @property
    def tile_names_shown(self) -> bool:
        """Whether tiles show their names in their borders."""
        ...

    def toggle_tile_names(self) -> None:
        """Show the tile names when hidden and hide them when shown."""

    def set_decorated(self, *, decorated: bool) -> None:
        """Toggle the window's title bar."""

    def set_opacity(self, opacity: float) -> None:
        """Change the window's opacity."""

    def set_font_scale(self, scale: float) -> None:
        """Change the scale fonts are drawn at."""

    def apply_theme(self, theme_name: str) -> None:
        """Apply a theme by snake_case name."""
