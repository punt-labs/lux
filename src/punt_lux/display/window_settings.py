# pyright: reportMissingModuleSource=false
"""WindowSettings -- the display's own window preferences, and how each is applied.

Decoration, opacity, font scale, theme and tile names belong to the person at the
display: a menu changes them, a Hub may ask for a theme, and a query reads them
back. Each setting is held here beside the call that makes it true on the live
window, so the render loop neither stores them nor knows how a GLFW attribute or a
theme is applied.
"""

from __future__ import annotations

import dataclasses
import logging
from importlib import import_module
from typing import TYPE_CHECKING, Self, cast, final

from imgui_bundle import hello_imgui

from punt_lux.display.glfw_window import GlfwWindow
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.theme.scale import Scale
from punt_lux.display.theme.style_writer import ImGuiStyleWriter
from punt_lux.wire.model.messages.menu import UnknownThemeError

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.menus.window_preferences import NamedTheme
    from punt_lux.display.theme.scale import ScaledStyle

logger = logging.getLogger(__name__)

__all__ = ["WindowSettings"]


@dataclasses.dataclass(frozen=True, slots=True)
class _Preferences:
    """What the window is set to now; a change makes a new one."""

    decorated: bool
    opacity: float
    font_scale: float
    theme: LuxTheme
    tile_names_shown: bool


@final
class WindowSettings:
    """The window's decoration, opacity, font scale, theme and tile names."""

    _prefs: _Preferences
    _on_theme: Callable[[LuxTheme], None]
    _is_styled: bool  # a theme has been written into ImGui's style
    __slots__ = ("_is_styled", "_on_theme", "_prefs")

    def __new__(
        cls, on_theme: Callable[[LuxTheme], None] = lambda _theme: None
    ) -> Self:
        """Build the defaults; ``on_theme`` hears of each theme the window takes."""
        self = super().__new__(cls)
        self._on_theme = on_theme
        self._is_styled = False
        self._prefs = _Preferences(
            decorated=True,
            opacity=1.0,
            font_scale=1.0,
            theme=LuxTheme.dark(),
            tile_names_shown=True,
        )
        return self

    @property
    def themes(self) -> list[NamedTheme]:
        """The themes the window offers."""
        return list(LuxTheme.offered())

    @property
    def decorated(self) -> bool:
        """Whether the window has its title bar."""
        return self._prefs.decorated

    @property
    def opacity(self) -> float:
        """The window's opacity, 0.0 transparent to 1.0 opaque."""
        return self._prefs.opacity

    @property
    def font_scale(self) -> float:
        """The scale every font is drawn at."""
        return self._prefs.font_scale

    @property
    def current_theme(self) -> str:
        """The snake_case name of the theme in force."""
        return self._prefs.theme.name

    @property
    def theme(self) -> LuxTheme:
        """The theme in force, which owns every colour it changes."""
        return self._prefs.theme

    @property
    def tile_names_shown(self) -> bool:
        """Whether each tile shows its name in its top border."""
        return self._prefs.tile_names_shown

    def window_report(self, **_kwargs: object) -> dict[str, object]:
        """Report opacity, the stored 0.5-3.0 font scale, decoration, and idle rate."""
        return {
            "opacity": self._prefs.opacity,
            "font_scale": self._prefs.font_scale,
            "decorated": self._prefs.decorated,
            "fps_idle": hello_imgui.get_runner_params().fps_idling.fps_idle,
        }

    def theme_report(self, **_kwargs: object) -> dict[str, object]:
        """Report the current theme and the switchable themes as bare names."""
        return {
            "current": self._prefs.theme.name,
            "available": [t.name for t in LuxTheme.offered()],
        }

    def start(self) -> None:
        """Once the window exists: wear the theme, and stop reshows stealing focus.

        GLFW and HelloImGui cannot suppress the one focus grab macOS gives a
        freshly-created process's first show (a documented limit, not a defect this
        call is meant to close); this stops every grab on a respawned display's later
        reshows.
        """
        self._glfw_window().set_focus_on_show(focus=False)
        self._wear(self._prefs.theme)

    def restyle(self) -> None:
        """Write the theme in force into ImGui's style again.

        HelloImGui styles the window from its own theme while it sets up, so the
        theme is written once that is done.
        """
        self._wear(self._prefs.theme)

    def hold_sizes(self, style: ScaledStyle) -> None:
        """Take the scale of ``style``, then write the theme's sizes at it.

        HelloImGui scales the whole style once more after it reads the desktop's
        scale, which would leave every size scaled twice.
        """
        Scale.follow(style)
        if self._is_styled:
            ImGuiStyleWriter(import_module("imgui_bundle.imgui")).resize()

    def set_decorated(self, *, decorated: bool) -> None:
        """Toggle the window's title bar."""
        self._prefs = dataclasses.replace(self._prefs, decorated=decorated)
        self._glfw_window().set_decorated(decorated=decorated)

    def set_opacity(self, opacity: float) -> None:
        """Change the window's opacity."""
        self._prefs = dataclasses.replace(self._prefs, opacity=opacity)
        self._glfw_window().set_opacity(opacity=opacity)

    def set_font_scale(self, scale: float) -> None:
        """Change the scale fonts are drawn at, from the next frame."""
        self._prefs = dataclasses.replace(self._prefs, font_scale=scale)

    def toggle_tile_names(self) -> None:
        """Show the tiles' names if they are hidden, else hide them."""
        self._prefs = dataclasses.replace(
            self._prefs, tile_names_shown=not self._prefs.tile_names_shown
        )

    def apply_theme(self, theme_name: str) -> None:
        """Take on the theme called ``theme_name``; refuse and log any other."""
        try:
            theme = LuxTheme.named(theme_name)
        except UnknownThemeError as error:
            logger.warning("%s", error)
            return
        self._wear(theme)

    def _wear(self, theme: LuxTheme) -> None:
        ImGuiStyleWriter(import_module("imgui_bundle.imgui")).write(theme)
        self._prefs = dataclasses.replace(self._prefs, theme=theme)
        self._is_styled = True
        self._on_theme(theme)

    @staticmethod
    def _glfw_window() -> GlfwWindow:
        """Return a control handle to the process's live GLFW window."""
        # The imgui_bundle stub omits get_glfw_window_address, so the call is untyped.
        address = cast(
            "int",
            hello_imgui.get_glfw_window_address(),  # type: ignore[attr-defined]
        )
        return GlfwWindow(address)
